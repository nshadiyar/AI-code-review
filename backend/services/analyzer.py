import logging
import hashlib
import json
import re
from difflib import SequenceMatcher
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import desc, select
from models import AnalysisFinding, AnalysisRun, RunStatus
from services.git_service import GitService
from services.claude_service import ClaudeService

logger = logging.getLogger(__name__)


class Analyzer:
    PREVIOUS_REPORT_LIMIT = 20_000
    KNOWN_FINDINGS_LIMIT = 50
    KNOWN_FINDINGS_MATCH_LIMIT = 300
    STRUCTURED_BLOCK_PATTERN = re.compile(
        r"<analysis_findings_json>\s*(\{.*?\})\s*</analysis_findings_json>",
        re.DOTALL,
    )

    SKIP_FINDING_TITLES = {
        "summary",
        "детальный анализ",
        "подробный анализ",
        "results",
        "результаты анализа",
        "required actions",
        "требуемые действия",
        "problems with provided data",
        "проблемы с предоставленными данными",
        "git diff",
        "merge request analysis",
        "code review",
        "архитектурный анализ проекта",
    }

    SEVERITY_PATTERNS = [
        ("critical", ("critical", "критич", "blocker", "fatal")),
        ("high", ("high", "major", "важно", "серьез", "serious")),
        ("medium", ("medium", "warning", "warn", "умерен", "средн")),
        ("low", ("low", "minor", "nit", "small", "низк")),
    ]

    def __init__(self):
        self.git_service = GitService()
        self.claude_service = ClaudeService()

    async def run(self, run_id: int, db: AsyncSession) -> None:
        """
        Execute analysis for the given run ID.
        
        1. Load AnalysisRun from DB
        2. Set status to running
        3. Prepare repository
        4. Resolve repository workspace
        5. Run analysis
        6. Save results
        """
        analysis_run = None
        mr_branch_info = None
        previous_report_context = None
        
        try:
            # Load analysis run from database
            result = await db.execute(select(AnalysisRun).where(AnalysisRun.id == run_id))
            analysis_run = result.scalar_one_or_none()
            
            if not analysis_run:
                raise RuntimeError(f"Analysis run with ID {run_id} not found")
            
            logger.info(f"Starting analysis run {run_id}: {analysis_run.mode} for {analysis_run.repo_name}")

            if analysis_run.mode.value == "mr_review":
                if not analysis_run.mr_iid:
                    raise ValueError("MR IID is required for mr_review mode")

                mr_branch_info = await self.git_service.get_merge_request_branches(
                    repo_name=analysis_run.repo_name,
                    mr_iid=analysis_run.mr_iid,
                    project_id=analysis_run.project_id,
                )
                analysis_run.branch = mr_branch_info.source_branch
            
            # Update status to running
            analysis_run.status = RunStatus.running
            resolved_local_path = self._resolve_local_path(analysis_run)
            if analysis_run.local_path != resolved_local_path:
                analysis_run.local_path = resolved_local_path
            await db.commit()

            previous_report_context = await self._get_previous_report_context(analysis_run, db)
            
            if analysis_run.mode.value == "architecture":
                llm_response = await self.claude_service.analyze_repository_architecture(
                    run_id=analysis_run.id,
                    local_path=analysis_run.local_path,
                    repo_name=analysis_run.repo_name,
                    branch=analysis_run.branch,
                    model=analysis_run.model,
                    prompt_version=analysis_run.prompt_version,
                    previous_report_context=previous_report_context,
                )
            else:
                # MR review still relies on the API flow and local git checkout.
                await self.git_service.ensure_repo(
                    local_path=analysis_run.local_path,
                    repo_name=analysis_run.repo_name,
                    branch=analysis_run.branch
                )

                # Collect context based on analysis mode
                context = await self._collect_context(
                    analysis_run,
                    mr_branch_info=mr_branch_info,
                )
                
                # Run Claude analysis
                llm_response = await self.claude_service.analyze(
                    mode=analysis_run.mode.value,
                    context=context,
                    model=analysis_run.model,
                    prompt_version=analysis_run.prompt_version,
                    previous_report_context=previous_report_context,
                )

            llm_response = await self._store_findings_and_filter_response(
                analysis_run=analysis_run,
                db=db,
                llm_response=llm_response,
            )
            
            # Save successful results
            analysis_run.llm_response = llm_response
            analysis_run.status = RunStatus.done
            analysis_run.finished_at = datetime.utcnow()
            analysis_run.error_log = None  # Clear any previous errors
            
            await db.commit()
            
            logger.info(f"Analysis run {run_id} completed successfully")
            
        except Exception as e:
            error_msg = f"Analysis failed: {str(e)}"
            logger.error(f"Analysis run {run_id} failed: {error_msg}", exc_info=True)
            
            # Save error state
            if analysis_run:
                analysis_run.status = RunStatus.failed
                analysis_run.error_log = error_msg
                analysis_run.finished_at = datetime.utcnow()
                
                try:
                    await db.commit()
                except Exception as commit_error:
                    logger.error(f"Failed to save error state for run {run_id}: {commit_error}")
            
            # Background tasks should persist failure state without bubbling the exception
            return

    def _resolve_local_path(self, analysis_run: AnalysisRun) -> str:
        manual_local_path = (analysis_run.local_path or "").strip()

        if analysis_run.mode.value == "architecture":
            return self.git_service.build_managed_repo_path(
                repo_name=analysis_run.repo_name,
                branch=analysis_run.branch,
                mode="architecture",
            )

        if manual_local_path:
            return manual_local_path

        return self.git_service.build_managed_repo_path(
            repo_name=analysis_run.repo_name,
            branch=analysis_run.branch,
            mode="mr-review",
        )

    async def _get_previous_report_context(
        self,
        analysis_run: AnalysisRun,
        db: AsyncSession,
    ) -> str | None:
        known_findings_context = await self._get_known_findings_context(analysis_run, db)
        if known_findings_context:
            return known_findings_context

        previous_run = await self._get_previous_successful_run(analysis_run, db)
        if not previous_run or not previous_run.llm_response:
            return None

        previous_report = previous_run.llm_response.strip()
        if not previous_report:
            return None

        if len(previous_report) > self.PREVIOUS_REPORT_LIMIT:
            previous_report = (
                previous_report[: self.PREVIOUS_REPORT_LIMIT]
                + "\n\n[PREVIOUS REPORT TRUNCATED]"
            )

        logger.info(
            "Using previous run %s as baseline for run %s",
            previous_run.id,
            analysis_run.id,
        )

        finished_at = (
            previous_run.finished_at.isoformat()
            if previous_run.finished_at
            else "unknown"
        )

        return "\n".join(
            [
                "## Previous Successful Analysis Baseline",
                f"Previous run ID: {previous_run.id}",
                f"Completed at: {finished_at}",
                "Use the report below as already-known findings history.",
                "Do not repeat the same remarks unless their severity, scope, or evidence changed.",
                "",
                previous_report,
            ]
        )

    async def _get_previous_successful_run(
        self,
        analysis_run: AnalysisRun,
        db: AsyncSession,
    ) -> AnalysisRun | None:
        stmt = select(AnalysisRun).where(
            AnalysisRun.id != analysis_run.id,
            AnalysisRun.status == RunStatus.done,
            AnalysisRun.mode == analysis_run.mode,
            AnalysisRun.repo_name == analysis_run.repo_name,
        )

        if analysis_run.mode.value == "architecture":
            stmt = stmt.where(AnalysisRun.branch == analysis_run.branch)
        elif analysis_run.mr_iid:
            stmt = stmt.where(AnalysisRun.mr_iid == analysis_run.mr_iid)
        else:
            stmt = stmt.where(AnalysisRun.branch == analysis_run.branch)

        stmt = stmt.order_by(desc(AnalysisRun.created_at)).limit(1)
        result = await db.execute(stmt)
        return result.scalar_one_or_none()

    async def _get_known_findings_context(
        self,
        analysis_run: AnalysisRun,
        db: AsyncSession,
    ) -> str | None:
        stmt = (
            select(AnalysisFinding, AnalysisRun)
            .join(AnalysisRun, AnalysisFinding.run_id == AnalysisRun.id)
            .where(
                AnalysisRun.id != analysis_run.id,
                AnalysisRun.status == RunStatus.done,
                AnalysisRun.mode == analysis_run.mode,
                AnalysisRun.repo_name == analysis_run.repo_name,
            )
            .order_by(desc(AnalysisRun.created_at), desc(AnalysisFinding.id))
        )

        if analysis_run.mode.value == "architecture":
            stmt = stmt.where(AnalysisRun.branch == analysis_run.branch)
        elif analysis_run.mr_iid:
            stmt = stmt.where(AnalysisRun.mr_iid == analysis_run.mr_iid)
        else:
            stmt = stmt.where(AnalysisRun.branch == analysis_run.branch)

        result = await db.execute(stmt)
        rows = result.all()

        seen_fingerprints: set[str] = set()
        findings: list[str] = []

        for finding, run in rows:
            if finding.fingerprint in seen_fingerprints:
                continue
            seen_fingerprints.add(finding.fingerprint)

            summary = (finding.summary or "").strip()
            if len(summary) > 240:
                summary = summary[:240].rstrip() + "..."

            findings.append(
                "\n".join(
                    [
                        f"- [{finding.severity.upper()}] {finding.title}",
                        f"  Issue type: {finding.issue_type or 'unknown'}",
                        f"  Code line key: {finding.code_line_key or 'n/a'}",
                        f"  First seen in run {run.id}",
                        f"  Summary: {summary or 'No summary'}",
                    ]
                )
            )

            if len(findings) >= self.KNOWN_FINDINGS_LIMIT:
                break

        if not findings:
            return None

        logger.info(
            "Using %s known findings as baseline for run %s",
            len(findings),
            analysis_run.id,
        )

        return "\n".join(
            [
                "## Known Findings History",
                "The findings below were already reported in previous successful analyses for the same scope.",
                "Do not repeat them unless their severity, scope, or evidence changed.",
                "",
                *findings,
            ]
        )

    async def _store_findings_and_filter_response(
        self,
        analysis_run: AnalysisRun,
        db: AsyncSession,
        llm_response: str,
    ) -> str:
        display_report, findings = self._extract_structured_findings(llm_response)
        if not findings:
            findings = self._extract_findings(display_report)
        if not findings:
            logger.info("No structured findings extracted for run %s", analysis_run.id)
            return display_report

        known_findings = await self._get_known_findings(analysis_run, db)
        repeat_count = 0
        new_findings = []

        for finding in findings:
            matched_finding = self._find_matching_known_finding(finding, known_findings)
            is_repeat = matched_finding is not None
            if is_repeat:
                repeat_count += 1
            else:
                new_findings.append(finding)

            db.add(
                AnalysisFinding(
                    run_id=analysis_run.id,
                    fingerprint=finding["fingerprint"],
                    stable_key=finding.get("stable_key"),
                    code_line_key=finding.get("code_line_key"),
                    issue_type=finding.get("issue_type"),
                    category=finding.get("category"),
                    file_path=finding.get("file"),
                    line_start=self._to_int_or_none(finding.get("line_start") or finding.get("line")),
                    line_end=self._to_int_or_none(finding.get("line_end")),
                    status=finding.get("status"),
                    title=finding["title"],
                    severity=finding["severity"],
                    summary=finding["summary"],
                    is_repeat=is_repeat,
                )
            )

        await db.flush()

        logger.info(
            "Run %s extracted %s findings (%s new, %s repeated)",
            analysis_run.id,
            len(findings),
            len(new_findings),
            repeat_count,
        )

        if not new_findings:
            return "\n".join(
                [
                    "# Incremental Analysis",
                    "",
                    "No new findings compared with previous analyses for this scope.",
                    f"Suppressed repeated findings: {repeat_count}",
                ]
            )

        filtered_report = self._render_incremental_findings(
            findings=new_findings,
            repeat_count=repeat_count,
            source_report=display_report,
        )
        return filtered_report

    async def _get_known_findings(
        self,
        analysis_run: AnalysisRun,
        db: AsyncSession,
    ) -> list[AnalysisFinding]:
        stmt = (
            select(AnalysisFinding)
            .join(AnalysisRun, AnalysisFinding.run_id == AnalysisRun.id)
            .where(
                AnalysisRun.id != analysis_run.id,
                AnalysisRun.status == RunStatus.done,
                AnalysisRun.mode == analysis_run.mode,
                AnalysisRun.repo_name == analysis_run.repo_name,
            )
            .order_by(desc(AnalysisRun.created_at), desc(AnalysisFinding.id))
        )

        if analysis_run.mode.value == "architecture":
            stmt = stmt.where(AnalysisRun.branch == analysis_run.branch)
        elif analysis_run.mr_iid:
            stmt = stmt.where(AnalysisRun.mr_iid == analysis_run.mr_iid)
        else:
            stmt = stmt.where(AnalysisRun.branch == analysis_run.branch)

        result = await db.execute(stmt)
        return list(result.scalars().all())[: self.KNOWN_FINDINGS_MATCH_LIMIT]

    def _extract_findings(self, llm_response: str) -> list[dict[str, str]]:
        lines = llm_response.splitlines()
        findings: list[dict[str, str]] = []
        current_title = None
        current_severity = "unknown"
        current_summary_lines: list[str] = []

        def flush_current() -> None:
            nonlocal current_title, current_severity, current_summary_lines
            if not current_title:
                return

            summary = self._normalize_whitespace(" ".join(current_summary_lines))
            fingerprint = self._build_fingerprint(current_title, summary)
            findings.append(
                {
                    "fingerprint": fingerprint,
                    "title": current_title,
                    "severity": current_severity,
                    "summary": summary,
                }
            )
            current_title = None
            current_severity = "unknown"
            current_summary_lines = []

        for raw_line in lines:
            line = raw_line.strip()
            if not line or line.startswith("```"):
                continue

            title_candidate = self._extract_title_candidate(line)
            if title_candidate:
                flush_current()
                current_title = title_candidate
                current_severity = self._detect_severity(line)
                continue

            if current_title:
                if self._looks_like_new_structural_block(line):
                    flush_current()
                    next_title = self._extract_title_candidate(line)
                    if next_title:
                        current_title = next_title
                        current_severity = self._detect_severity(line)
                    continue

                if len(current_summary_lines) < 4:
                    current_summary_lines.append(line)

        flush_current()
        return findings

    def _extract_structured_findings(
        self,
        llm_response: str,
    ) -> tuple[str, list[dict[str, str]]]:
        match = self.STRUCTURED_BLOCK_PATTERN.search(llm_response)
        if not match:
            return llm_response.strip(), []

        payload_text = match.group(1).strip()
        markdown_report = self.STRUCTURED_BLOCK_PATTERN.sub("", llm_response).strip()

        try:
            payload = json.loads(payload_text)
        except json.JSONDecodeError as exc:
            logger.warning("Failed to parse structured findings JSON: %s", exc)
            return markdown_report, []

        findings_payload = payload.get("findings", [])
        if not isinstance(findings_payload, list):
            return markdown_report, []

        findings = []
        for item in findings_payload:
            normalized = self._normalize_structured_finding(item)
            if normalized:
                findings.append(normalized)

        return markdown_report, findings

    def _normalize_structured_finding(self, item: object) -> dict[str, str] | None:
        if not isinstance(item, dict):
            return None

        title = self._normalize_whitespace(str(item.get("title", "")))
        summary = self._normalize_whitespace(str(item.get("summary", "")))
        severity = self._normalize_severity(str(item.get("severity", "unknown")))
        category = self._normalize_whitespace(str(item.get("category", "other"))).lower() or "other"
        issue_type = self._normalize_issue_type(str(item.get("issue_type", "other")))
        file_path = self._normalize_whitespace(str(item.get("file", "")))
        stable_key = self._normalize_whitespace(str(item.get("stable_key", "")))
        line_start = self._parse_line_value(item.get("line_start", item.get("line")))
        line_end = self._parse_line_value(item.get("line_end"))
        code_line_key = self._normalize_whitespace(str(item.get("code_line_key", "")))
        if not code_line_key and file_path and line_start is not None:
            code_line_key = (
                f"{file_path}:{line_start}"
                if line_end in (None, line_start)
                else f"{file_path}:{line_start}-{line_end}"
            )

        if not title:
            return None

        fingerprint = self._build_structured_fingerprint(
            stable_key=stable_key,
            code_line_key=code_line_key,
            title=title,
            issue_type=issue_type,
            file_path=file_path,
            line_start=line_start,
            summary=summary,
        )

        stored_summary = summary
        metadata_parts = []
        if file_path:
            metadata_parts.append(f"file={file_path}")
        if line_start is not None:
            metadata_parts.append(f"line_start={line_start}")
        if line_end is not None:
            metadata_parts.append(f"line_end={line_end}")
        if code_line_key:
            metadata_parts.append(f"code_line_key={code_line_key}")
        if issue_type:
            metadata_parts.append(f"issue_type={issue_type}")
        if category:
            metadata_parts.append(f"category={category}")
        status = self._normalize_whitespace(str(item.get("status", ""))).lower()
        if status:
            metadata_parts.append(f"status={status}")
        if stable_key:
            metadata_parts.append(f"stable_key={stable_key}")
        if metadata_parts:
            stored_summary = (
                f"{summary}\n\n[metadata] {'; '.join(metadata_parts)}"
                if summary
                else f"[metadata] {'; '.join(metadata_parts)}"
            )

        return {
            "fingerprint": fingerprint,
            "title": title[:500],
            "severity": severity,
            "summary": stored_summary,
            "raw_summary": summary,
            "file": file_path,
            "line_start": str(line_start) if line_start is not None else "",
            "line_end": str(line_end) if line_end is not None else "",
            "code_line_key": code_line_key,
            "issue_type": issue_type,
            "category": category,
            "status": status,
            "stable_key": stable_key,
        }

    def _extract_title_candidate(self, line: str) -> str | None:
        text = re.sub(r"^#{1,6}\s*", "", line)
        text = re.sub(r"^[-*+]\s+", "", text)
        text = re.sub(r"^\d+\.\s+", "", text)
        text = text.replace("**", "").replace("__", "").strip(" :-\t")
        text = re.sub(r"^[^\wА-Яа-я]+", "", text)
        text = self._normalize_whitespace(text)
        lowered = text.lower()

        if not text or len(text) < 8:
            return None
        if lowered in self.SKIP_FINDING_TITLES:
            return None
        if "no new findings" in lowered or "нет новых замечаний" in lowered:
            return None
        if not self._detect_severity(text) and not any(ch == ":" for ch in line) and not line.startswith("#"):
            return None

        return text[:500]

    def _looks_like_new_structural_block(self, line: str) -> bool:
        return bool(
            re.match(r"^(#{1,6}\s|[-*+]\s|\d+\.\s)", line)
            or self._detect_severity(line)
        )

    def _detect_severity(self, text: str) -> str:
        lowered = text.lower()
        for severity, patterns in self.SEVERITY_PATTERNS:
            if any(pattern in lowered for pattern in patterns):
                return severity
        return "unknown"

    def _build_fingerprint(self, title: str, summary: str) -> str:
        normalized_title = self._normalize_for_fingerprint(title)
        summary_hint = self._normalize_for_fingerprint(summary)[:160]
        payload = f"{normalized_title}|{summary_hint}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _build_structured_fingerprint(
        self,
        stable_key: str,
        code_line_key: str,
        title: str,
        issue_type: str,
        file_path: str,
        line_start: int | None,
        summary: str,
    ) -> str:
        if stable_key:
            payload = self._normalize_for_fingerprint(stable_key)
        elif code_line_key and issue_type:
            payload = "|".join(
                [
                    self._normalize_for_fingerprint(code_line_key),
                    self._normalize_for_fingerprint(issue_type),
                ]
            )
        else:
            payload = "|".join(
                [
                    self._normalize_for_fingerprint(file_path),
                    self._normalize_for_fingerprint(issue_type),
                    self._normalize_for_fingerprint(title),
                    str(line_start or ""),
                ]
            )
            if not payload.strip("|"):
                payload = "|".join(
                    [
                        self._normalize_for_fingerprint(title),
                        self._normalize_for_fingerprint(summary)[:80],
                    ]
                )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _normalize_severity(self, severity: str) -> str:
        normalized = self._normalize_whitespace(severity).lower()
        if normalized in {"critical", "high", "medium", "low"}:
            return normalized
        return self._detect_severity(normalized)

    def _normalize_issue_type(self, issue_type: str) -> str:
        normalized = self._normalize_whitespace(issue_type).lower().replace(" ", "_").replace("-", "_")
        return normalized or "other"

    def _parse_line_value(self, value: object) -> int | None:
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.isdigit():
                return int(stripped)
        return None

    def _to_int_or_none(self, value: object) -> int | None:
        return self._parse_line_value(value)

    def _normalize_for_fingerprint(self, text: str) -> str:
        text = self._normalize_whitespace(text).lower()
        text = re.sub(r"run\s+\d+", "run", text)
        text = re.sub(r"\b\d+\b", "", text)
        text = re.sub(r"[^\wа-я]+", " ", text, flags=re.IGNORECASE)
        return self._normalize_whitespace(text)

    def _normalize_whitespace(self, text: str) -> str:
        return re.sub(r"\s+", " ", text or "").strip()

    def _render_incremental_findings(
        self,
        findings: list[dict[str, str]],
        repeat_count: int,
        source_report: str,
    ) -> str:
        lines = [
            "# Incremental Analysis",
            "",
            f"New findings: {len(findings)}",
            f"Suppressed repeated findings: {repeat_count}",
            "",
            "## New or Changed Findings",
        ]

        for finding in findings:
            severity = finding["severity"].upper()
            metadata = []
            if finding.get("issue_type"):
                metadata.append(f"Issue type: {finding['issue_type']}")
            if finding.get("category"):
                metadata.append(f"Category: {finding['category']}")
            if finding.get("file"):
                location = finding["file"]
                if finding.get("line_start"):
                    location = f"{location}:{finding['line_start']}"
                    if finding.get("line_end") and finding.get("line_end") != finding.get("line_start"):
                        location = f"{location}-{finding['line_end']}"
                metadata.append(f"Location: `{location}`")
            if finding.get("code_line_key"):
                metadata.append(f"Code line key: `{finding['code_line_key']}`")
            if finding.get("status"):
                metadata.append(f"Status: {finding['status']}")
            lines.extend(
                [
                    f"### [{severity}] {finding['title']}",
                    finding.get("raw_summary") or finding["summary"] or "No summary provided.",
                    *(metadata if metadata else []),
                    "",
                ]
            )

        summary_section = self._extract_summary_section(source_report)
        if summary_section:
            lines.extend(["## Source Summary", summary_section])

        return "\n".join(lines).strip()

    def _extract_summary_section(self, report: str) -> str | None:
        lines = []
        for raw_line in report.splitlines():
            line = raw_line.strip()
            if not line:
                if lines:
                    lines.append("")
                continue
            if line.startswith("## ") and lines:
                break
            if line.startswith("# "):
                continue
            lines.append(line)
            if len("\n".join(lines)) > 1000:
                break

        summary = "\n".join(lines).strip()
        return summary or None

    def _find_matching_known_finding(
        self,
        finding: dict[str, str],
        known_findings: list[AnalysisFinding],
    ) -> AnalysisFinding | None:
        best_match = None
        best_score = 0.0

        for known in known_findings:
            score = self._calculate_finding_similarity(finding, known)
            if score > best_score:
                best_score = score
                best_match = known

        return best_match if best_score >= 0.82 else None

    def _calculate_finding_similarity(
        self,
        current: dict[str, str],
        known: AnalysisFinding,
    ) -> float:
        current_fingerprint = current.get("fingerprint", "")
        if current_fingerprint and known.fingerprint and current_fingerprint == known.fingerprint:
            return 1.0

        current_code_line_key = current.get("code_line_key", "")
        known_code_line_key = known.code_line_key or ""
        current_issue_type = current.get("issue_type", "")
        known_issue_type = known.issue_type or ""
        current_file = current.get("file", "")
        known_file = known.file_path or ""
        current_title = current.get("title", "")
        known_title = known.title or ""
        current_summary = current.get("raw_summary") or current.get("summary", "")
        known_summary = known.summary or ""

        score = 0.0

        if current_code_line_key and known_code_line_key and current_code_line_key == known_code_line_key:
            score += 0.45
        elif current_file and known_file and current_file == known_file:
            score += 0.20

        if current_issue_type and known_issue_type and current_issue_type == known_issue_type:
            score += 0.25
        elif current.get("category") and known.category and current["category"] == known.category:
            score += 0.10

        score += 0.20 * self._text_similarity(current_title, known_title)
        score += 0.10 * self._text_similarity(current_summary, known_summary)
        score += 0.10 * self._token_overlap(
            f"{current_title} {current_summary}",
            f"{known_title} {known_summary}",
        )

        current_line = self._to_int_or_none(current.get("line_start"))
        known_line = known.line_start
        if current_line is not None and known_line is not None:
            if abs(current_line - known_line) <= 2:
                score += 0.10
            elif abs(current_line - known_line) <= 5:
                score += 0.05

        if current.get("severity") and known.severity and current["severity"] == known.severity:
            score += 0.05

        return min(score, 1.0)

    def _text_similarity(self, left: str, right: str) -> float:
        normalized_left = self._normalize_for_fingerprint(left)
        normalized_right = self._normalize_for_fingerprint(right)
        if not normalized_left or not normalized_right:
            return 0.0
        return SequenceMatcher(None, normalized_left, normalized_right).ratio()

    def _token_overlap(self, left: str, right: str) -> float:
        left_tokens = set(self._normalize_for_fingerprint(left).split())
        right_tokens = set(self._normalize_for_fingerprint(right).split())
        if not left_tokens or not right_tokens:
            return 0.0
        intersection = len(left_tokens & right_tokens)
        union = len(left_tokens | right_tokens)
        return intersection / union if union else 0.0

    async def _collect_context(self, analysis_run: AnalysisRun, mr_branch_info=None) -> str:
        """
        Collect context for analysis based on the mode.
        
        Args:
            analysis_run: The analysis run configuration
            
        Returns:
            Context string for Claude analysis
        """
        if analysis_run.mode.value == "architecture":
            return await self._collect_architecture_context(analysis_run)
        elif analysis_run.mode.value == "mr_review":
            return await self._collect_mr_review_context(
                analysis_run,
                mr_branch_info=mr_branch_info,
            )
        else:
            raise ValueError(f"Unsupported analysis mode: {analysis_run.mode}")

    async def _collect_architecture_context(self, analysis_run: AnalysisRun) -> str:
        """Collect context for architecture analysis."""
        logger.info(f"Collecting architecture context for {analysis_run.repo_name}")
        
        # Get file tree
        file_tree = await self.git_service.get_file_tree(
            local_path=analysis_run.local_path,
            max_files=200
        )
        
        # Get key files content
        key_files_content = await self.git_service.get_key_files_content(
            local_path=analysis_run.local_path
        )
        
        # Combine context
        context_parts = [
            "# Архитектурный анализ проекта",
            f"**Репозиторий**: {analysis_run.repo_name}",
            f"**Ветка**: {analysis_run.branch}",
            "",
            "## Структура файлов проекта",
            "```",
            file_tree,
            "```",
            "",
            "## Содержимое ключевых файлов",
            key_files_content
        ]
        
        return "\n".join(context_parts)

    async def _collect_mr_review_context(self, analysis_run: AnalysisRun, mr_branch_info=None) -> str:
        """Collect context for MR review analysis."""
        logger.info(f"Collecting MR review context for {analysis_run.repo_name}")
        
        if not analysis_run.mr_iid:
            raise ValueError("MR IID is required for mr_review mode")
        
        if mr_branch_info is None:
            mr_branch_info = await self.git_service.get_merge_request_branches(
                repo_name=analysis_run.repo_name,
                mr_iid=analysis_run.mr_iid,
                project_id=analysis_run.project_id,
            )

        base_branch = mr_branch_info.target_branch
        source_branch = mr_branch_info.source_branch
        
        diff_content = await self.git_service.get_mr_diff(
            local_path=analysis_run.local_path,
            branch=source_branch,
            base_branch=base_branch
        )
        
        # Combine context
        context_parts = [
            "# Code Review: Merge Request Analysis",
            f"**Репозиторий**: {analysis_run.repo_name}",
            f"**MR**: {analysis_run.mr_iid}",
            f"**Ветка**: {analysis_run.branch} → {base_branch}",
            "",
            "## Git Diff",
            "```diff",
            diff_content,
            "```"
        ]
        
        return "\n".join(context_parts)

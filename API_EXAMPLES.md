# API Examples - AI Code Reviewer

## Базовые эндпоинты

### Health Check

```bash
curl http://localhost:8000/api/health
```

Ответ:
```json
{
  "status": "ok"
}
```

### Получение списка всех анализов

```bash
curl http://localhost:8000/api/runs
```

Ответ:
```json
[
  {
    "id": 1,
    "status": "done",
    "mode": "architecture",
    "repo_name": "myorg/myproject",
    "local_path": "/repos/myproject",
    "branch": "main",
    "project_id": null,
    "mr_iid": null,
    "prompt_version": "v1",
    "model": "claude-3-5-sonnet-20241022",
    "assignee": null,
    "llm_response": "# Архитектурный анализ...",
    "error_log": null,
    "created_at": "2024-03-26T10:00:00.000Z",
    "finished_at": "2024-03-26T10:05:00.000Z"
  }
]
```

### Получение конкретного анализа

```bash
curl http://localhost:8000/api/runs/1
```

### Создание нового архитектурного анализа

```bash
curl -X POST http://localhost:8000/api/runs \
  -H "Content-Type: application/json" \
  -d '{
    "mode": "architecture",
    "repo_name": "myorg/myproject",
    "local_path": "/repos/myproject",
    "branch": "main",
    "prompt_version": "v1",
    "model": "claude-3-5-sonnet-20241022",
    "assignee": "developer1"
  }'
```

### Создание MR Review анализа

```bash
curl -X POST http://localhost:8000/api/runs \
  -H "Content-Type: application/json" \
  -d '{
    "mode": "mr_review",
    "repo_name": "myorg/myproject",
    "local_path": "/repos/myproject",
    "branch": "feature/new-feature",
    "project_id": "123",
    "mr_iid": "42",
    "prompt_version": "v1",
    "model": "claude-3-5-sonnet-20241022",
    "assignee": "reviewer1"
  }'
```

### Повторный запуск анализа

```bash
curl -X POST http://localhost:8000/api/runs/1/rerun
```

## Python примеры

### Создание анализа с помощью requests

```python
import requests
import time

# Создание нового анализа
response = requests.post('http://localhost:8000/api/runs', json={
    "mode": "architecture",
    "repo_name": "myorg/myproject", 
    "local_path": "/repos/myproject",
    "branch": "main",
    "model": "claude-3-5-sonnet-20241022",
    "assignee": "developer1"
})

if response.status_code == 200:
    run_data = response.json()
    run_id = run_data['id']
    print(f"Created analysis run {run_id}")
    
    # Ожидание завершения
    while True:
        status_response = requests.get(f'http://localhost:8000/api/runs/{run_id}')
        if status_response.status_code == 200:
            run_info = status_response.json()
            status = run_info['status']
            print(f"Status: {status}")
            
            if status == 'done':
                print("Analysis completed!")
                print("Results:", run_info['llm_response'][:200] + "...")
                break
            elif status == 'failed':
                print("Analysis failed:", run_info['error_log'])
                break
            else:
                time.sleep(5)  # Ждем 5 секунд
        else:
            print("Error checking status")
            break
```

### Асинхронный пример с aiohttp

```python
import aiohttp
import asyncio

async def create_and_monitor_analysis():
    async with aiohttp.ClientSession() as session:
        # Создание анализа
        async with session.post('http://localhost:8000/api/runs', json={
            "mode": "mr_review",
            "repo_name": "myorg/myproject",
            "local_path": "/repos/myproject", 
            "branch": "feature/new-feature",
            "mr_iid": "42",
            "model": "claude-3-5-sonnet-20241022"
        }) as resp:
            if resp.status == 200:
                run_data = await resp.json()
                run_id = run_data['id']
                print(f"Created analysis run {run_id}")
                
                # Мониторинг статуса
                while True:
                    async with session.get(f'http://localhost:8000/api/runs/{run_id}') as status_resp:
                        if status_resp.status == 200:
                            run_info = await status_resp.json()
                            status = run_info['status']
                            print(f"Status: {status}")
                            
                            if status in ['done', 'failed']:
                                return run_info
                            
                            await asyncio.sleep(5)

# Запуск
result = asyncio.run(create_and_monitor_analysis())
```

## JavaScript примеры

### Fetch API

```javascript
// Создание анализа
async function createAnalysis() {
    const response = await fetch('http://localhost:8000/api/runs', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({
            mode: 'architecture',
            repo_name: 'myorg/myproject',
            local_path: '/repos/myproject',
            branch: 'main',
            model: 'claude-3-5-sonnet-20241022',
            assignee: 'developer1'
        })
    });
    
    if (response.ok) {
        const runData = await response.json();
        console.log('Created analysis run:', runData.id);
        return runData.id;
    } else {
        console.error('Failed to create analysis');
    }
}

// Мониторинг статуса
async function monitorAnalysis(runId) {
    while (true) {
        const response = await fetch(`http://localhost:8000/api/runs/${runId}`);
        if (response.ok) {
            const runInfo = await response.json();
            console.log('Status:', runInfo.status);
            
            if (runInfo.status === 'done') {
                console.log('Analysis completed!');
                console.log('Results:', runInfo.llm_response.substring(0, 200) + '...');
                break;
            } else if (runInfo.status === 'failed') {
                console.error('Analysis failed:', runInfo.error_log);
                break;
            }
            
            await new Promise(resolve => setTimeout(resolve, 5000));
        } else {
            console.error('Error checking status');
            break;
        }
    }
}

// Использование
createAnalysis().then(runId => {
    if (runId) {
        monitorAnalysis(runId);
    }
});
```

## Bash скрипты

### Простой скрипт для создания анализа

```bash
#!/bin/bash

API_BASE="http://localhost:8000/api"
REPO_NAME="myorg/myproject"
LOCAL_PATH="/repos/myproject"
BRANCH="main"

# Создание анализа
echo "Creating analysis..."
RESPONSE=$(curl -s -X POST "$API_BASE/runs" \
  -H "Content-Type: application/json" \
  -d "{
    \"mode\": \"architecture\",
    \"repo_name\": \"$REPO_NAME\",
    \"local_path\": \"$LOCAL_PATH\",
    \"branch\": \"$BRANCH\",
    \"model\": \"claude-3-5-sonnet-20241022\"
  }")

RUN_ID=$(echo $RESPONSE | jq -r '.id')
echo "Created analysis run: $RUN_ID"

# Мониторинг статуса
echo "Monitoring analysis..."
while true; do
    STATUS_RESPONSE=$(curl -s "$API_BASE/runs/$RUN_ID")
    STATUS=$(echo $STATUS_RESPONSE | jq -r '.status')
    
    echo "Status: $STATUS"
    
    if [ "$STATUS" = "done" ]; then
        echo "Analysis completed successfully!"
        break
    elif [ "$STATUS" = "failed" ]; then
        echo "Analysis failed!"
        echo $STATUS_RESPONSE | jq -r '.error_log'
        break
    fi
    
    sleep 5
done
```

### Скрипт для массового анализа

```bash
#!/bin/bash

API_BASE="http://localhost:8000/api"

# Список репозиториев для анализа
REPOS=(
    "org1/project1"
    "org1/project2" 
    "org2/project3"
)

for repo in "${REPOS[@]}"; do
    echo "Starting analysis for $repo..."
    
    local_path="/repos/$(basename $repo)"
    
    curl -X POST "$API_BASE/runs" \
      -H "Content-Type: application/json" \
      -d "{
        \"mode\": \"architecture\",
        \"repo_name\": \"$repo\",
        \"local_path\": \"$local_path\",
        \"branch\": \"main\",
        \"model\": \"claude-3-5-sonnet-20241022\"
      }"
    
    echo "Analysis queued for $repo"
done

echo "All analyses queued!"
```

## Интеграция с CI/CD

### GitLab CI пример

```yaml
# .gitlab-ci.yml
stages:
  - code-review

ai-code-review:
  stage: code-review
  script:
    - |
      curl -X POST "$AI_REVIEWER_URL/api/runs" \
        -H "Content-Type: application/json" \
        -d "{
          \"mode\": \"mr_review\",
          \"repo_name\": \"$CI_PROJECT_PATH\",
          \"local_path\": \"/repos/$CI_PROJECT_NAME\",
          \"branch\": \"$CI_COMMIT_REF_NAME\",
          \"mr_iid\": \"$CI_MERGE_REQUEST_IID\",
          \"model\": \"claude-3-5-sonnet-20241022\"
        }"
  only:
    - merge_requests
  variables:
    AI_REVIEWER_URL: "https://your-ai-reviewer.com"
```

### GitHub Actions пример

```yaml
# .github/workflows/ai-review.yml
name: AI Code Review

on:
  pull_request:
    types: [opened, synchronize]

jobs:
  ai-review:
    runs-on: ubuntu-latest
    steps:
      - name: Trigger AI Review
        run: |
          curl -X POST "${{ secrets.AI_REVIEWER_URL }}/api/runs" \
            -H "Content-Type: application/json" \
            -d "{
              \"mode\": \"mr_review\",
              \"repo_name\": \"${{ github.repository }}\",
              \"local_path\": \"/repos/${{ github.event.repository.name }}\",
              \"branch\": \"${{ github.head_ref }}\",
              \"mr_iid\": \"${{ github.event.number }}\",
              \"model\": \"claude-3-5-sonnet-20241022\"
            }"
```
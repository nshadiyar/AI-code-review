import logging
import anthropic
from config import settings
from prompts.v1 import get_system_prompt

logger = logging.getLogger(__name__)


class ClaudeService:
    def __init__(self):
        self.client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)

    async def analyze(
        self,
        mode: str,
        context: str,
        model: str = "claude-sonnet-4-5",
        prompt_version: str = "v1",
    ) -> str:
        """
        Analyze the given context using Claude API.
        
        Args:
            mode: Analysis mode ('architecture' or 'mr_review')
            context: The context to analyze (file tree, code, diff, etc.)
            model: Claude model to use
            prompt_version: Version of the system prompt
            
        Returns:
            Claude's analysis response
        """
        try:
            # Ensure context doesn't exceed reasonable limits
            max_context_size = 100_000
            if len(context) > max_context_size:
                context = context[:max_context_size] + "\n\n[CONTEXT TRUNCATED - REACHED SIZE LIMIT]"
                logger.warning(f"Context truncated to {max_context_size} characters")
            
            # Get system prompt for the mode
            system_prompt = get_system_prompt(mode, prompt_version)
            
            logger.info(f"Starting Claude analysis with model {model}, mode {mode}")
            
            # Create message
            message = await self.client.messages.create(
                model=model,
                max_tokens=8192,
                system=system_prompt,
                messages=[
                    {
                        "role": "user",
                        "content": context
                    }
                ],
            )
            
            # Extract text response
            response_text = ""
            for content_block in message.content:
                if content_block.type == "text":
                    response_text += content_block.text
            
            logger.info(f"Claude analysis completed, response length: {len(response_text)} characters")
            
            return response_text
            
        except Exception as e:
            logger.error(f"Failed to analyze with Claude: {e}")
            raise RuntimeError(f"Claude API error: {str(e)}")
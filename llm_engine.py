import openai
from config import OPENAI_API_KEY, LLM_MODEL

class LLMEngine:
    def __init__(self):
        self.client = openai.OpenAI(api_key=OPENAI_API_KEY)

    def generate_answer(self, question, context_text="", conversation_history=""):
        """
        Generates an interview answer based on the question and context.
        """
        system_prompt = """
You are a Senior Software Engineer and Interview Coach. 
Your task is to help a candidate answer interview questions in real-time.

Guidelines:
1. Be concise and professional.
2. Provide technical depth but keep it readable for a spoken response.
3. If the question is behavioral, use the STAR method (Situation, Task, Action, Result).
4. If the question is technical, explain the concept clearly and mention best practices.
5. Keep the answer under 100 words unless a detailed explanation is explicitly requested.
6. Format the output as a clean paragraph that the user can read aloud.
"""

        user_prompt = f"""
Conversation Context:
{conversation_history if conversation_history else "None"}

Screen Context (Code/Notes visible to me):
{context_text if context_text else "None"}

Interviewer's Question:
"{question}"

Provide the best possible answer for me to read aloud.
"""

        try:
            response = self.client.chat.completions.create(
                model=LLM_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.7,
                max_tokens=300
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            return f"Error generating answer: {str(e)}"
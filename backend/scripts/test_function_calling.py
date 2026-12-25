from google import genai
from google.genai import types

from app.config import settings
from app.agent.gemini import gemini_api_key


def main():

    client = genai.Client(
        api_key=gemini_api_key(),

        http_options=types.HttpOptions(
            timeout=30000,
            retry_options=types.HttpRetryOptions(
                attempts=1
            ),
        ),
    )

    try:

        print("Testing model:", settings.gemini_model)

        function = types.FunctionDeclaration(
            name="view_cart",
            description="Retrieve the current food cart",
            parameters_json_schema={
                "type": "object",
                "properties": {},
            },
        )

        tool = types.Tool(
            function_declarations=[function]
        )

        user_message = types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text="Check my cart and tell me the total."
                )
            ],
        )

        print("\nStep 1: Requesting function call")

        response = client.models.generate_content(
            model=settings.gemini_model,

            contents=[user_message],

            config=types.GenerateContentConfig(
                tools=[tool],

                automatic_function_calling=(
                    types.AutomaticFunctionCallingConfig(
                        disable=True
                    )
                ),

                tool_config=types.ToolConfig(
                    function_calling_config=(
                        types.FunctionCallingConfig(
                            mode="ANY"
                        )
                    )
                ),
            ),
        )

        if not response.function_calls:
            raise RuntimeError(
                "Gemini did not generate a function call"
            )

        function_call = response.function_calls[0]

        print("Function:", function_call.name)

        assert function_call.name == "view_cart"

        print("Function calling successful")

        print("\nStep 2: Returning simulated tool result")

        tool_response = types.Content(
            role="user",

            parts=[
                types.Part(
                    function_response=types.FunctionResponse(
                        id=function_call.id,
                        name=function_call.name,

                        response={
                            "success": True,
                            "data": {
                                "items": [
                                    {
                                        "name": "Paneer Tikka",
                                        "quantity": 1,
                                        "price": 250,
                                    }
                                ],
                                "total": 250,
                                "currency": "INR",
                            },
                        },
                    )
                )
            ],
        )

        final_response = client.models.generate_content(
            model=settings.gemini_model,

            contents=[
                user_message,
                response.candidates[0].content,
                tool_response,
            ],

            config=types.GenerateContentConfig(
                tools=[tool],

                automatic_function_calling=(
                    types.AutomaticFunctionCallingConfig(
                        disable=True
                    )
                ),

                tool_config=types.ToolConfig(
                    function_calling_config=(
                        types.FunctionCallingConfig(
                            mode="NONE"
                        )
                    )
                ),
            ),
        )

        print("\nFinal response:")
        print(final_response.text)

        assert final_response.text
        assert "250" in final_response.text

        print("\nFUNCTION CALLING TEST PASSED")

    finally:

        client.close()


if __name__ == "__main__":

    main()
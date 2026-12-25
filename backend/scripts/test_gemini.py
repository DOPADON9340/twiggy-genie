import time

from google import genai
from google.genai import types

from app.agent.gemini import gemini_api_key


client = genai.Client(
    api_key=gemini_api_key(),

    http_options=types.HttpOptions(
        timeout=20000,

        retry_options=types.HttpRetryOptions(
            attempts=1,
        ),
    ),
)


def test_model(model_name):

    print(f"\nTesting: {model_name}")

    started = time.perf_counter()

    try:

        response = client.models.generate_content(
            model=model_name,

            contents="Reply with only Hello",

            config=types.GenerateContentConfig(
                max_output_tokens=256,
            ),
        )

        elapsed = round(
            time.perf_counter() - started,
            2,
        )

        if not response.text:

            print("FAILED: Empty response")

            return False

        print("STATUS: WORKING")
        print("Response:", response.text)
        print("Latency:", elapsed, "seconds")

        return True

    except Exception as exc:

        print("STATUS: FAILED")
        print("Error:", str(exc)[:300])

        return False


def main():

    print("=" * 50)
    print("TWIGGY GENIE MODEL TEST")
    print("=" * 50)

    models = []

    for model in client.models.list():

        name = model.name or ""

        if (
            "flash" in name.lower()
            and not any(
                word in name.lower()
                for word in [
                    "image",
                    "audio",
                    "tts",
                    "live",
                    "embedding",
                ]
            )
        ):

            models.append(
                name.removeprefix("models/")
            )

    print("\nAvailable Flash models:")

    for model in models:

        print("-", model)

    working_models = []

    # Limit API usage during diagnostics.

    for model in models[:5]:

        if test_model(model):

            working_models.append(model)

        time.sleep(2)

    print("\n" + "=" * 50)
    print("WORKING MODELS")
    print("=" * 50)

    if working_models:

        for model in working_models:

            print(model)

    else:

        print("No tested model responded successfully.")

    client.close()


if __name__ == "__main__":

    main()
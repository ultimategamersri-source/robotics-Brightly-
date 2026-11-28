# robotics-Brightly-

Brightly is a service and rescue rover (a talking guide in the spirit of a protocol droid, a helper in a crisis)
with three modes: institutional (web chatbot), standby (talks to and guides people, follows instructors)
and crisis (assists people, with a human support portal).

* Plan, hardware inventory and build order: [docs/PLAN.md](docs/PLAN.md)
* LLM layer with Gemini/NVIDIA key swap: [software/llm](software/llm)

## Quick start (LLM layer)

```bash
cd software/llm
cp .env.example .env        # put your keys in .env; it is git-ignored
python3 -m unittest -v      # offline tests, no keys needed
python3 -m brightly_llm --both "Say hello"   # checks each key on its own
python3 -m brightly_llm "Where is the library?"
python3 -m brightly_llm --status
```

In code:

```python
from brightly_llm import from_env, load_dotenv, AllProvidersFailed
load_dotenv()
llm = from_env()
try:
    r = llm.ask("Where is room 12?", system="You are Brightly, a helpful robot.")
    print(r.text, r.provider)
except AllProvidersFailed:
    print("No internet: use offline script")
```

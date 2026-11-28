"""Quick manual test:  python -m brightly_llm "Say hello like a polite robot"
Add --status to print provider health, or --both to call each provider once."""
import json
import logging
import sys

from . import AllProvidersFailed, FailoverLLM, from_env, load_dotenv

SYSTEM = ("You are Brightly, a polite, helpful service robot. "
          "Answer in one to three short spoken sentences.")


def main(argv):
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    load_dotenv()
    llm = from_env()
    if "--status" in argv:
        print(json.dumps(llm.status(), indent=2))
        return 0
    prompt = " ".join(a for a in argv if not a.startswith("--")) or "Introduce yourself."
    if "--both" in argv:
        # Check each key on its own, so you know both work before relying on failover.
        for p in llm._slots:
            solo = FailoverLLM([p.provider], timeout_s=llm._timeout)
            try:
                r = solo.ask(prompt, system=SYSTEM)
                print(f"[{r.provider} OK {r.latency_s:.1f}s] {r.text}")
            except AllProvidersFailed as e:
                print(f"[{p.provider.name} FAILED] {e.errors[0][1]}")
        return 0
    try:
        r = llm.ask(prompt, system=SYSTEM)
    except AllProvidersFailed as e:
        print(f"Every provider failed: {e}")
        return 1
    note = f" (after {', '.join(r.failed_over_from)} failed)" if r.failed_over_from else ""
    print(f"[{r.provider}/{r.model} {r.latency_s:.1f}s{note}] {r.text}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

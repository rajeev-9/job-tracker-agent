"""Chat with the agent:         python main.py
See the list without any AI:  python main.py --list"""

import argparse

import anthropic

from agent import Agent, AgentStopped
from tracker import Tracker


def show(applications):
    if not applications:
        print("No applications saved yet.")
    for a in applications:
        print(f"{a['applied_on']}  {a['status']:<10} {a['company']} - {a['role']}")


def approve(name: str, data: dict) -> bool:
    details = ", ".join(f"{key}: {value}" for key, value in data.items() if value is not None)
    answer = input(f"  Allow {name.replace('_', ' ')} ({details})? [y/N] ")
    return answer.strip().lower() in ("y", "yes")


def chat(tracker: Tracker):
    agent = Agent(tracker, approve)
    print("Ask about your job applications. Press Enter on an empty line to quit.")
    while text := input("\nYou: ").strip():
        try:
            print(f"\nAgent: {agent.ask(text)}")
        except AgentStopped as problem:
            print(f"\n{problem} Please try again.")
        except anthropic.AuthenticationError:
            print("\nClaude did not accept your sign-in or API key.")
        except anthropic.RateLimitError:
            print("\nToo many requests. Wait a minute and try again.")
        except anthropic.APIStatusError as error:
            print(f"\nClaude returned an error: {error.message}")
        except anthropic.APIConnectionError:
            print("\nCould not reach Claude. Check your internet connection.")
        except TypeError as error:
            if "authentication" not in str(error):
                raise
            print("\nClaude is not set up yet. See 'Set up Claude' in the README.")
            return


def main():
    parser = argparse.ArgumentParser(description="Track job applications with an AI agent.")
    parser.add_argument("--list", action="store_true", help="show saved applications and exit")
    parser.add_argument("--db", default="applications.db", help="database file to use")
    args = parser.parse_args()
    tracker = Tracker(args.db)
    try:
        show(tracker.list()) if args.list else chat(tracker)
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        tracker.close()


if __name__ == "__main__":
    main()

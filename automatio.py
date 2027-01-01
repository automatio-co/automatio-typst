#!/usr/bin/env python3
"""Asks the questions of a Typst document that uses the package automatio, and writes the answers to automatio.json.

usage: python automatio.py [--file automatio.json] [--again] [--max 20] document.typ [-- options for typst]

Needs Python 3.9 and the typst command. The API key comes from the environment variable AUTOMATIO_API_KEY or from the
file automatio-key.txt in your home folder. Each new question uses credits of your Automatio account.
"""
import argparse
import datetime
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

VERSION = "1.0.0"
SERVER = os.environ.get("AUTOMATIO_URL", "https://automatio.ai")  # another address only for tests


class Failed(Exception):
    """One question has no answer, the next may have one."""

    def __init__(self, text, credits=0):
        super().__init__(text)
        self.credits = credits


def say(text):
    print("automatio:", text, file=sys.stderr)


class Same(urllib.request.HTTPRedirectHandler):
    """The key goes to one server only."""

    def redirect_request(self, *args):
        return None


def call(key, path, body=None):
    request = urllib.request.Request(
        SERVER + "/api/v1" + path,
        None if body is None else json.dumps(body).encode(),
        {"Authorization": "Bearer " + key, "Content-Type": "application/json", "User-Agent": "automatio-typst/" + VERSION},
    )
    try:
        with urllib.request.build_opener(Same).open(request, timeout=30) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as problem:
        if problem.code in (401, 403):
            sys.exit("automatio: the API key was refused")
        if problem.code == 402:
            sys.exit("automatio: the Automatio account has no credits left")
        raise Failed(f"automatio.ai answered with {problem.code}") from None
    except (OSError, ValueError):
        raise Failed("no connection to automatio.ai") from None


def ask(key, question, columns):
    if columns is None:
        form = (
            '{"answer": "...", "sources": [...]}. The answer is in the language of the question, plain text of at most 600'
            " characters, without addresses in it."
        )
    else:
        form = (
            f'{{"rows": [...], "sources": [...]}}. Each row is an array of {len(columns)} values in the order of these columns: '
            f"{json.dumps(columns, ensure_ascii=False)}. Write numbers as JSON numbers without units or separators for thousands."
            " Write null for a value you did not find, never a guess. At most 100 rows."
        )
    goal = (
        f"{question}\n\nAnswer with one JSON object and nothing else: no Markdown, no text around it. {form}"
        " sources: the addresses of the pages with these facts, at most three."
    )
    job = call(key, "/agent", {"goal": goal, "idempotencyKey": f"typst-{uuid.uuid4()}"})["jobId"]
    since, misses = time.monotonic(), 0
    while time.monotonic() - since < 300:
        time.sleep(4)
        try:
            run = call(key, "/agent/" + job)
            misses = 0
        except Failed:
            misses += 1
            if misses == 5:
                raise
            continue
        if run.get("status") == "running":
            continue
        credits = run.get("creditsSpent") or 0
        if run.get("status") != "completed" or not run.get("result"):
            raise Failed(f"no answer, the run ended as {run.get('status')}", credits)
        answer = read(run["result"], columns)
        if answer is None:
            raise Failed("the answer has not the form that was asked for", credits)
        return answer, credits
    raise Failed("no answer after five minutes")


def read(text, columns):
    """The JSON object in an answer, checked, so that the document can trust its form."""
    try:
        data = json.loads(text[text.index("{") : text.rindex("}") + 1])
        sources = [s for s in data.get("sources") or [] if isinstance(s, str) and s.startswith(("http://", "https://"))]
        if columns is None:
            good, out = isinstance(data["answer"], str) and data["answer"].strip(), {"answer": data["answer"].strip()}
        else:
            rows = data["rows"]
            good = rows and all(
                len(row) == len(columns) and all(cell is None or isinstance(cell, (str, int, float)) for cell in row) for row in rows
            )
            out = {"rows": [[str(c) if isinstance(c, bool) else c for c in row] for row in rows]}
    except (ValueError, KeyError, TypeError, AttributeError):
        good = False
    return {**out, "sources": sources[:3]} if good else None


def find_key():
    key = os.environ.get("AUTOMATIO_API_KEY", "")
    file = pathlib.Path.home() / "automatio-key.txt"
    if not key.strip() and file.is_file():
        key = file.read_text(encoding="utf-8-sig")
    if not key.strip():
        sys.exit(f"automatio: no API key. Make one at automatio.ai and put it in the file {file}")
    if not key.strip().isascii() or len(key.split()) != 1:
        sys.exit("automatio: the API key was refused")
    return key.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, usage=argparse.SUPPRESS)
    parser.add_argument("document", type=pathlib.Path)
    parser.add_argument("--file", type=pathlib.Path, help="the file with the answers (automatio.json beside the document)")
    parser.add_argument("--again", action="store_true", help="ask all questions of the document once more")
    parser.add_argument("--max", type=int, default=20, help="ask at most this many questions (20)")
    own, rest = sys.argv[1:], []
    if "--" in own:
        own, rest = own[: own.index("--")], own[own.index("--") + 1 :]
    options = parser.parse_args(own)
    file = options.file or options.document.parent / "automatio.json"
    if not file.exists():
        file.write_text("[]\n", encoding="utf-8")
        say(f"made {file}")
    answers = json.loads(file.read_text(encoding="utf-8"))

    try:
        version = subprocess.run(["typst", "--version"], stdout=subprocess.PIPE, check=True, text=True).stdout.split()[1]
        if [int(part) for part in version.split("-")[0].split(".")[:2]] >= [0, 15]:
            command = ["eval", "query(<automatio-question>).map(it => it.value)", "--in", str(options.document)]
        else:
            command = ["query", str(options.document), "<automatio-question>", "--field", "value"]
        found = subprocess.run(["typst", *command, *rest], stdout=subprocess.PIPE, check=True).stdout
    except FileNotFoundError:
        sys.exit("automatio: the typst command is missing")
    except subprocess.CalledProcessError:
        sys.exit("automatio: typst cannot read the document, see above")
    questions = []
    for question in json.loads(found):
        if question not in questions:
            questions.append(question)

    def place(question):
        return next((i for i, a in enumerate(answers) if (a["question"], a.get("columns")) == (question["question"], question["columns"])), None)

    todo = [q for q in questions if options.again or place(q) is None]
    if not todo:
        say("all questions have an answer")
        return 0
    if len(todo) > options.max:
        sys.exit(f"automatio: {len(todo)} questions are open and --max is {options.max}. Nothing was asked")
    key, failed, spent = find_key(), 0, 0
    for number, question in enumerate(todo, 1):
        say(f"question {number} of {len(todo)}: {question['question']}")
        try:
            answer, credits = ask(key, question["question"], question["columns"])
        except Failed as problem:
            failed += 1
            spent += problem.credits
            say(f"  {problem}")
            continue
        spent += credits
        entry = {"question": question["question"]}
        if question["columns"] is not None:
            entry["columns"] = question["columns"]
        entry.update(answer, asked=datetime.date.today().isoformat(), credits=credits)
        if place(question) is None:
            answers.append(entry)
        else:
            answers[place(question)] = entry
        # After each answer, so that nothing is lost when the next one fails.
        file.write_text(json.dumps(answers, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    say(f"{len(todo) - failed} answered, {failed} failed, {spent} credits")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

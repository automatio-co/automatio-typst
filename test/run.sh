#!/usr/bin/env bash
# test/run.sh <new folder>: the whole way of a document, with a stand-in for automatio.ai. Needs typst and pdftotext.
set -uo pipefail
root=$(cd "$(dirname "$0")/.." && pwd) work=$1 bad=0
python=$(command -v python3 || command -v python)
check() { if eval "$2" > /dev/null 2>&1; then echo "ok    $1"; else echo "FAIL  $1"; bad=1; fi; }
mkdir -p "$work" && cp -r "$root/lib.typ" "$root/typst.toml" "$root/automatio.py" "$root/test" "$work/" && cd "$work/test" || exit 1
"$python" stand_in.py > stand_in.log 2>&1 &
trap "kill $!" EXIT
sleep 1
export AUTOMATIO_URL=http://127.0.0.1:9000 HOME="$PWD" USERPROFILE="$PWD" PYTHONUTF8=1
unset AUTOMATIO_API_KEY
run() { "$python" ../automatio.py test.typ "$@" -- --root .. > out.txt 2>&1; }
run; check "no key: the script says where it goes, and makes the file" "grep automatio-key.txt out.txt && test -f automatio.json"
typst compile --root .. test.typ empty.pdf; check "compiles without answers" "[ $? = 0 ] && test -s empty.pdf"
AUTOMATIO_API_KEY=wrong run; check "a wrong key" "grep refused out.txt"
echo test-key > automatio-key.txt
run --max 2; check "the limit" "grep '6 questions are open.*Nothing was asked' out.txt"
run; check "two of six fail, and the script says so" "[ $? = 1 ] && grep '4 answered, 2 failed, 288 credits' out.txt"; cat out.txt
run; check "answers are not asked again" "grep -c '^automatio: question' out.txt | grep -x 2"
typst compile --root .. test.typ test.pdf; check "compiles with answers" "[ $? = 0 ]"
typst compile --root .. --ppi 90 test.typ test.png
if pdftotext -v 2>&1 | grep -qi poppler; then  # the pdftotext of Git for Windows prints other characters
  pdftotext -layout test.pdf
  check "the answer" "grep -F 'Zur Brücke' test.txt && grep -F 'opens at 9 €.' test.txt"
  check "the sources" "grep -F 'https://example.org/a_b?c=%C3%A9, https://example.com/, ' test.txt && grep -F '(2 sources' test.txt"
  check "the table, with a missing value" "grep 'Danube *2850.5 *–' test.txt && grep '– *1870 *3' test.txt"
  check "the rows" "grep -F 'Volga 3530' test.txt"
  check "what has no answer" "[ \$(grep -o '??' test.txt | wc -l) = 2 ]"
  check "eight questions in the document" "grep 'Questions: 8' test.txt"
fi
printf '#import "/lib.typ": automatio\n#automatio((a: 1))' > wrong.typ
typst compile --root .. wrong.typ > wrong.txt 2>&1; check "a wrong file is explained" "grep 'automatio expects the content of the file' wrong.txt"
"$python" - <<'P' || bad=1
import json, sys
rows = [json.loads(line) for line in open("sent.jsonl", encoding="utf-8") if "test-key" in line]
goals = [row["goal"] for row in rows]
checks = {
    "the question came whole": any(g.startswith('Where is "coffee" in Köln? 50% \\ off #1 $x$\n\nAnswer with one JSON object') for g in goals),
    "the columns too": any('3 values in the order of these columns: ["River", "Length in km", "Rank"].' in g for g in goals),
    "every question has a number of its own": len({row["idempotencyKey"] for row in rows}) == len(rows) == 8,
}
for name, good in checks.items():
    print("ok   " if good else "FAIL ", name)
sys.exit(not all(checks.values()))
P
unset AUTOMATIO_URL
echo '[]' > automatio.json; run; check "the real server refuses a wrong key" "grep refused out.txt"
exit $bad

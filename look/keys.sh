set -x
mkdir -p out; S=/tmp/service; ditto /Applications/NEXUS.app/Contents/Resources/service $S
cp $S/nexus-python $S/one; cp $S/nexus-python $S/two
codesign -f -s - -i nexus-one $S/one; codesign -f -s - -i nexus-two $S/two
codesign -dvvv $S/one 2>&1 | grep -i "cdhash\|identifier\|signature"; codesign -dvvv $S/two 2>&1 | grep -i "cdhash\|identifier\|signature"
codesign -dvvv /Applications/NEXUS.app/Contents/Resources/service/nexus-service 2>&1 | grep -i "cdhash\|identifier\|signature"
security default-keychain; security show-keychain-info; security list-keychains
$S/one look/keys.py set claude secret-of-one
$S/one look/keys.py get claude
$S/one look/keys.py has claude
$S/two look/keys.py has claude
$S/two look/keys.py quiet claude
$S/two look/keys.py get claude > out/asked.txt 2>&1 &
asked=$!
sleep 5; screencapture -x out/question.png
python - <<'PY'
import Quartz
for o in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, 0)[:9]:
    print(o["kCGWindowOwnerName"], repr(o.get("kCGWindowName")), o["kCGWindowLayer"], {k: int(v) for k, v in o["kCGWindowBounds"].items()})
PY
# Another thread or program meanwhile: is the keychain shut for everybody until that is answered?
$S/one look/keys.py get claude &
other=$!; sleep 3; kill -0 $other 2>/dev/null && echo "the other one waits too" || echo "the other one has its answer"
$S/two look/keys.py quiet claude &
quiet=$!; sleep 3; kill -0 $quiet 2>/dev/null && echo "the quiet one waits too" || echo "the quiet one has its answer"
kill $asked; sleep 1; cat out/asked.txt
$S/two look/keys.py set claude secret-of-two
$S/two look/keys.py get claude
$S/one look/keys.py quiet claude
$S/two look/keys.py delete claude
$S/one look/keys.py set other of-one; $S/two look/keys.py delete other; $S/one look/keys.py has other

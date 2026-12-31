set -x
mkdir -p out; S=/tmp/service; ditto /Applications/NEXUS.app/Contents/Resources/service $S
for n in one two three; do cp $S/nexus-python $S/$n; codesign -f -s - -i nexus-$n $S/$n; done
security create-keychain -p pass trial.keychain; security default-keychain -s trial.keychain; security unlock-keychain -p pass trial.keychain; security set-keychain-settings trial.keychain
security list-keychains -d user -s trial.keychain login.keychain-db
K=look/keys.py
$S/one $K "add:first=of-one" get:first
echo "--- another version asks, and is allowed once"
$S/two $K get:first > out/two.txt 2>&1 & a=$!
python look/press.py 1-allow allow; sleep 1; kill -0 $a 2>/dev/null && { echo "it still waits"; kill $a; }; cat out/two.txt
$S/two $K quiet get:first "add:second=of-two" get:second delete:first loud delete:first
echo "--- the third, and always"
$S/three $K get:second > out/three.txt 2>&1 & a=$!
python look/press.py 2-always always; sleep 1; kill -0 $a 2>/dev/null && { echo "it still waits"; kill $a; }; cat out/three.txt
$S/three $K quiet get:second delete:second
echo "--- the third, and no"
$S/three $K get:first > out/no.txt 2>&1 & a=$!
python look/press.py 3-deny deny; sleep 1; kill -0 $a 2>/dev/null && { echo "it still waits"; kill $a; }; cat out/no.txt
echo "--- the tool of macOS"
security find-generic-password -s NEXUS -a first | grep -v "^    0x" | head -20
security delete-generic-password -s NEXUS -a first; echo "deleted: $?"
security delete-generic-password -s NEXUS -a second; echo "deleted: $?"
security dump-keychain trial.keychain | grep -c "NEXUS"
echo "--- the list of all"
$S/one $K "add:a=1" "add:b=2"; $S/two $K "add:c=3"
security default-keychain -s login.keychain-db

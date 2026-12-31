mkdir -p out; export PYTHONHOME=$(python -c "import sys; print(sys.base_prefix)")
from=$(python -c "import sys, os; print(os.path.join(sys.base_prefix, 'Resources/Python.app/Contents/MacOS/Python'))"); ls -l "$from" || from=$(python -c "import sys, os; print(os.path.realpath(sys.executable))")
for n in one two three; do cp "$from" /tmp/$n; codesign -f -s - -i nexus-$n /tmp/$n; done
security create-keychain -p pass trial.keychain; security default-keychain -s trial.keychain; security unlock-keychain -p pass trial.keychain; security set-keychain-settings trial.keychain
security list-keychains -d user -s trial.keychain login.keychain-db
echo "== the first version keeps two keys"; /tmp/one look/keys.py one fill; /tmp/one look/keys.py one read
echo "== an update, and a yes"; /tmp/two look/keys.py two yes
echo "== the same version once more"; /tmp/two look/keys.py two read
echo "== another update, a no, and a new key"; /tmp/three look/keys.py three no
echo "== the same version once more"; /tmp/three look/keys.py three read
security delete-keychain trial.keychain; security default-keychain -s login.keychain-db

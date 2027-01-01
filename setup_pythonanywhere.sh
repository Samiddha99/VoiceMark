#!/bin/bash
# Prepares the portal on PythonAnywhere. Safe to run again after uploading a newer version.
# Use:  bash ~/FacultyManagement/setup_pythonanywhere.sh 3.13      (the Python version chosen on the Web page)
set -e
VERSION="$1"
if [ -z "$VERSION" ]; then echo "Add the Python version you chose on the Web page, for example: bash $0 3.13"; exit 1; fi
if ! command -v "python$VERSION" >/dev/null; then echo "python$VERSION is not on this server. Use the version you chose on the Web page."; exit 1; fi

PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NAME="$(whoami | tr '[:upper:]' '[:lower:]')"
SITE="$NAME.${PYTHONANYWHERE_DOMAIN:-pythonanywhere.com}"
VENV="$HOME/.virtualenvs/portal"
WSGI="${WSGI_DIR:-/var/www}/$(echo "$SITE" | tr '.' '_')_wsgi.py"

if [ ! -f "$WSGI" ]; then echo "The web app was not found. Add it on the Web page first (Manual configuration), then run this again."; exit 1; fi

echo "1/4 Installing packages. This takes a few minutes."
if [ ! -x "$VENV/bin/python$VERSION" ]; then "python$VERSION" -m venv --clear "$VENV"; fi
"$VENV/bin/python" -m pip install --quiet --no-cache-dir --disable-pip-version-check -r "$PROJECT/requirements.txt"

echo "2/4 Writing the settings"
if [ ! -f "$PROJECT/.env" ]; then
cat > "$PROJECT/.env" <<SETTINGS
DEBUG=0
HTTPS=1
NETWORK_DISK=1
ALLOWED_HOSTS=$SITE
CSRF_TRUSTED_ORIGINS=https://$SITE
SITE_URL=https://$SITE
# Change to 0 after your organisation is registered, then press Reload on the Web page.
ALLOW_REGISTRATION=1
SETTINGS
fi

echo "3/4 Preparing the database and static files"
cd "$PROJECT"
"$VENV/bin/python" manage.py migrate --verbosity 0
"$VENV/bin/python" manage.py collectstatic --noinput --verbosity 0

echo "4/4 Connecting the web app"
cat > "$WSGI" <<CODE
import os
import sys

sys.path.insert(0, "$PROJECT")
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"

from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()
CODE

echo
echo "Ready. On the Web page:"
echo "  - set Virtualenv to  $VENV"
echo "  - press Reload, then open  https://$SITE"
echo "To open the Django admin panel, register your organisation first and then run:"
echo "  $VENV/bin/python $PROJECT/manage.py make_superuser YOUR-EMAIL"

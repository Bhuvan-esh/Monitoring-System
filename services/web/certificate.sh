#!/bin/sh
# Makes a certificate for this server unless the college put its own (fpf.crt and fpf.key) in /tls.
# WEB_NAMES: the addresses people type, separated by commas, such as 192.0.2.10,gate.college.example
set -eu
cd /tls
if [ -f fpf.crt ] && [ ! -f made-here ]; then
    echo "Using the certificate supplied in /tls"
    exit 0
fi
names="DNS:localhost,IP:127.0.0.1"
for name in $(echo "${WEB_NAMES:-}" | tr ',' ' '); do
    case "$name" in
        *[!0-9.]*) names="$names,DNS:$name" ;;
        *) names="$names,IP:$name" ;;
    esac
done
# New if there is none, the addresses changed, or it ends within 60 days
if [ "$(cat made-here 2>/dev/null)" = "$names" ] && openssl x509 -in fpf.crt -noout -checkend 5184000 >/dev/null; then
    exit 0
fi
printf '%s\n' '[req]' 'distinguished_name=dn' 'x509_extensions=ext' 'prompt=no' '[dn]' 'CN=Faculty Movement Monitoring' '[ext]' \
    "subjectAltName=$names" 'basicConstraints=critical,CA:FALSE' 'keyUsage=critical,digitalSignature' 'extendedKeyUsage=serverAuth' > /tmp/request.cnf
umask 077
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 800 -config /tmp/request.cnf -keyout fpf.key -out fpf.crt 2>/dev/null
echo "$names" > made-here
echo "Made a certificate for $names"

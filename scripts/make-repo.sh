#!/bin/bash
# Turn repo/*.deb into a signed flat apt repository:
# Packages, Packages.gz, Release, Release.gpg and InRelease.
#
# Usage: ./scripts/make-repo.sh
#
# Signing key selection (the archive signing key is unchanged since 12.x):
#   MOTH_GPG_KEY=<keyid|fingerprint>   use that secret key
#   MOTH_GPG_KEY=<armored private key> import it into a temporary keyring
#                                      and sign with its primary key (CI)
#   (unset)                            look up the archive key by fingerprint
#   MOTH_GPG_PASSPHRASE=<passphrase>   unlock a passphrase-protected key
#                                      non-interactively (CI)
#   MOTH_SKIP_SIGN=1                   unsigned local test repository only
#
# If packaging/moth-keyring/moth-archive-keyring.gpg is present the Release
# must be signed by the matching key; the script verifies InRelease with gpgv
# and copies the public keyring next to Release for publishing.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO="${REPO:-$ROOT/repo}"
KEYRING="$ROOT/packaging/moth-keyring/moth-archive-keyring.gpg"
GPG="${GPG:-gpg}"

[ -d "$REPO" ] || {
    echo "ERROR: $REPO not found; run scripts/make-packages.sh first" >&2
    exit 1
}

cd "$REPO"
rm -f Packages Packages.gz Release Release.gpg InRelease Release.tmp

dpkg-scanpackages -m . /dev/null > Packages
gzip -9c Packages > Packages.gz
# Write to a temporary file: apt-ftparchive would otherwise hash the empty
# Release created by the shell redirection and list Release inside itself.
apt-ftparchive \
    -o APT::FTPArchive::Release::Origin="MOTH OS" \
    -o APT::FTPArchive::Release::Label="MOTH OS" \
    -o APT::FTPArchive::Release::Suite="moth" \
    -o APT::FTPArchive::Release::Codename="moth" \
    -o APT::FTPArchive::Release::Architectures="all amd64 i386" \
    release . > Release.tmp
mv Release.tmp Release

# ---- sign -------------------------------------------------------------------
SIGN_KEY="${MOTH_GPG_KEY:-}"
IMPORT_HOME=""
# An armored private key may be passed directly (CI secret): import it into a
# temporary GNUPGHOME and sign with the primary key fingerprint. Use a shell
# pattern match instead of `printf | grep -q`, which fails under pipefail
# when grep exits early and printf gets SIGPIPE.
ARMORED_KEY=0
case "$SIGN_KEY" in
    *"BEGIN PGP PRIVATE KEY BLOCK"*) ARMORED_KEY=1 ;;
esac
if [ -n "$SIGN_KEY" ] && [ "$ARMORED_KEY" = 1 ]; then
    # (armored key handling below)
    # Normalise secrets pasted into CI: literal "\n" / "\r" escapes (common
    # when the key is stored escaped, with or without real newlines), CRLF
    # line endings, stray spaces and text around the armor block. Base64
    # armor never contains a backslash, so the substitution is safe.
    SIGN_KEY="${SIGN_KEY//\\r/}"
    SIGN_KEY="${SIGN_KEY//\\n/$'\n'}"
    SIGN_KEY="$(printf '%s\n' "$SIGN_KEY" | tr -d '\r' |
        sed -n '/-----BEGIN PGP PRIVATE KEY BLOCK-----/,/-----END PGP PRIVATE KEY BLOCK-----/p' |
        sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
    IMPORT_HOME="$(mktemp -d)"
    chmod 700 "$IMPORT_HOME"
    export GNUPGHOME="$IMPORT_HOME"
    if ! printf '%s\n' "$SIGN_KEY" | "$GPG" --batch --quiet --import; then
        echo "ERROR: could not import the armored key in MOTH_GPG_KEY." >&2
        # Structure only (line count and character classes), never key material.
        echo "       Normalised key: $(printf '%s\n' "$SIGN_KEY" | wc -l) lines:" >&2
        printf '%s\n' "$SIGN_KEY" | awk '{
            n = length($0)
            b64 = gsub(/[A-Za-z0-9+\/=]/, "&")
            printf "       line %d: length=%d base64_chars=%d other=%d\n", NR, n, b64, n - b64
        }' >&2
        rm -rf "$IMPORT_HOME"
        exit 1
    fi
    SIGN_KEY="$("$GPG" --batch --with-colons --list-secret-keys 2>/dev/null |
        awk -F: '$1 == "fpr" { print $10; exit }')" || true
    if [ -z "$SIGN_KEY" ]; then
        echo "ERROR: MOTH_GPG_KEY contains no secret key." >&2
        rm -rf "$IMPORT_HOME"
        exit 1
    fi
    echo "Imported the armored signing key: $SIGN_KEY"
fi
ARCHIVE_FPR="DC181961AEEFC176D809917A54A958D0051A5060"
if [ -z "$SIGN_KEY" ] && command -v "$GPG" >/dev/null 2>&1; then
    SIGN_KEY="$("$GPG" --batch --with-colons --list-secret-keys "$ARCHIVE_FPR" 2>/dev/null |
        awk -F: '$1 == "fpr" { print $10; exit }')" || true
fi
if [ -n "$SIGN_KEY" ] && [ "$ARMORED_KEY" = 0 ]; then
    # Structure-only diagnostic: never print key material, only its shape.
    _lines="$(printf '%s\n' "$SIGN_KEY" | wc -l)"
    _has_begin=no; _has_private=no; _has_dash=no
    case "$SIGN_KEY" in *"-----BEGIN"*) _has_begin=yes ;; esac
    case "$SIGN_KEY" in *"PRIVATE KEY"*) _has_private=yes ;; esac
    case "$SIGN_KEY" in *"-----"*) _has_dash=yes ;; esac
    echo "MOTH_GPG_KEY is not an armored block (length=${#SIGN_KEY}, lines=${_lines}," \
         "has_begin=${_has_begin}, has_private=${_has_private}, has_dashes=${_has_dash});" \
         "using it as a key id/fingerprint." >&2
fi

if [ "${MOTH_SKIP_SIGN:-0}" = "1" ]; then
    echo "WARNING: MOTH_SKIP_SIGN=1 is set; Release is NOT signed." >&2
    rm -f Release.gpg InRelease
elif [ -n "$SIGN_KEY" ]; then
    # MOTH_GPG_PASSPHRASE lets CI sign with a passphrase-protected key without
    # an interactive pinentry (loopback pinentry, passphrase on fd 3).
    sign_release() {
        if [ -n "${MOTH_GPG_PASSPHRASE:-}" ]; then
            "$GPG" --batch --yes --local-user "$SIGN_KEY" \
                --digest-algo SHA256 --pinentry-mode loopback --passphrase-fd 3 \
                "$@" 3<<<"$MOTH_GPG_PASSPHRASE"
        else
            "$GPG" --batch --yes --local-user "$SIGN_KEY" \
                --digest-algo SHA256 "$@"
        fi
    }
    sign_release --armor --detach-sign --output Release.gpg Release
    sign_release --clearsign --output InRelease Release
    if command -v gpgv >/dev/null 2>&1 && [ -r "$KEYRING" ]; then
        if ! gpgv --keyring "$KEYRING" InRelease >/dev/null 2>&1; then
            echo "ERROR: InRelease does not verify with $KEYRING." >&2
            echo "       The signing key and packaging/moth-keyring/moth-archive-keyring.gpg must match." >&2
            exit 1
        fi
    fi
    echo "Signed Release with key $SIGN_KEY"
else
    if [ -e "$KEYRING" ]; then
        cat >&2 <<EOF
ERROR: $KEYRING exists, so the repository must be signed, but no secret
signing key was found. Import the MOTH OS archive key (or set MOTH_GPG_KEY).
For a throwaway unsigned test repository set MOTH_SKIP_SIGN=1.
EOF
        exit 1
    fi
    echo "WARNING: no signing key found; writing an unsigned Release." >&2
fi

# Publish the public keyring next to Release so downloads can be verified.
if [ -r "$KEYRING" ]; then
    cp "$KEYRING" moth-archive-keyring.gpg
    if command -v "$GPG" >/dev/null 2>&1; then
        KEY_FPR="$("$GPG" --batch --with-colons --show-keys "$KEYRING" 2>/dev/null |
            awk -F: '$1 == "fpr" { print $10; exit }')" || true
        if [ -n "$KEY_FPR" ]; then
            "$GPG" --batch --armor --export "$KEY_FPR" \
                > moth-archive-keyring.asc
        fi
    fi
fi

# Tear down the temporary signing keyring after exporting the public key.
if [ -n "$IMPORT_HOME" ]; then
    rm -rf "$IMPORT_HOME"
    unset GNUPGHOME
fi

echo "Repository: $REPO"
grep -E '^(Package|Version|Architecture):' Packages | paste - - - | sed 's/^/  /'
echo
ls -lh Packages Packages.gz Release InRelease Release.gpg \
    moth-archive-keyring.gpg 2>/dev/null || true

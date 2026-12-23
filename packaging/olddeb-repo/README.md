# OldDeb apt repository

This package adds

```
deb [signed-by=/usr/share/keyrings/olddeb-archive-keyring.gpg] https://qqqqr250.github.io/olddeb/repo ./
```

to `/etc/apt/sources.list.d/olddeb.list`, and installs the repository
signing key at `/usr/share/keyrings/olddeb-archive-keyring.gpg`.

After installing it:

```sh
sudo apt update
sudo apt install olddeb-base olddeb-desktop olddeb-browser
```

or, in one step, `sudo olddeb-enable-repo --install`.

From then on, OldDeb components update in place:

```sh
sudo apt update && sudo apt upgrade
```

## Signing key

The repository `Release` file is signed with the OldDeb archive key:

```
OldDeb Archive Signing Key <olddeb@users.noreply.github.com>
Fingerprint: DC18 1961 AEEF C176 D809  917A 54A9 58D0 051A 5060
```

The public key is installed at
`/usr/share/keyrings/olddeb-archive-keyring.gpg`; `apt` uses it because of
the `signed-by=` option above. The key is also published at
<https://qqqqr250.github.io/olddeb/repo/olddeb-archive-keyring.gpg> (and as
ASCII armor in `olddeb-archive-keyring.asc`). To check the key that is
installed on a machine:

```sh
gpg --show-keys --with-fingerprint /usr/share/keyrings/olddeb-archive-keyring.gpg
```

To verify a downloaded `Release`/`InRelease` manually:

```sh
gpgv --keyring /usr/share/keyrings/olddeb-archive-keyring.gpg olddeb/repo/InRelease
```

Packages are served over HTTPS from GitHub Pages. The amd64 `olddeb-browser`
package downloads the pinned Helium tarball during installation; the tarball
is not stored in the repository.

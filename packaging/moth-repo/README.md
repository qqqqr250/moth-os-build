# MOTH OS apt repository

This package adds

```
deb [signed-by=/usr/share/keyrings/moth-archive-keyring.gpg] https://qqqqr250.github.io/moth-os/repo ./
```

to `/etc/apt/sources.list.d/moth.list`, and depends on `moth-keyring`, which
installs the repository signing key at
`/usr/share/keyrings/moth-archive-keyring.gpg`. The legacy 12.x mirror URL
`https://qqqqr250.github.io/olddeb/repo` stays available for systems whose apt
sources still point there until they migrate.

After installing it:

```sh
sudo apt update
sudo apt install moth-base moth-desktop moth-browser
```

(or `moth-desk` for the whole desktop scenario, both in one step with
`sudo moth-enable-repo --install`).

From then on, MOTH OS components update in place:

```sh
sudo apt update && sudo apt upgrade
```

Systems from the 12.x series migrate on upgrade: the legacy transitional
package pulls in `moth-repo` and `moth-keyring`, and the old
`/etc/apt/sources.list.d/olddeb.list` is removed. The state files under
`/etc/olddeb` (firewall rules, desktop choice, installed marker) are migrated
to `/etc/moth` by `moth-base`'s postinst.

## Signing key

The repository `Release` file is signed with the archive signing key from
the 12.x series (identity and fingerprint unchanged so existing systems keep
trusting the repository):

```
Fingerprint: DC18 1961 AEEF C176 D809  917A 54A9 58D0 051A 5060
```

The public key is installed at
`/usr/share/keyrings/moth-archive-keyring.gpg`; `apt` uses it because of
the `signed-by=` option above. The key is also published as
`moth-archive-keyring.gpg` (and as ASCII armor in `moth-archive-keyring.asc`)
next to the repository's `Release` file. To check the key that is installed on
a machine:

```sh
gpg --show-keys --with-fingerprint /usr/share/keyrings/moth-archive-keyring.gpg
```

To verify a downloaded `Release`/`InRelease` manually:

```sh
gpgv --keyring /usr/share/keyrings/moth-archive-keyring.gpg InRelease
```

Packages are served over HTTPS from GitHub Pages. The amd64 `moth-browser`
package downloads the pinned Helium tarball during installation; the tarball
is not stored in the repository.

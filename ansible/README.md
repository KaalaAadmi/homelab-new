# Setting up the box with Ansible

Run from the Mac, against a fresh **Ubuntu Server 26.04 LTS** with OpenSSH on and the same username
as before. The whole rebuild (backup first) is in the main README, "Rebuilding the box".

## Once, on the Mac

```bash
brew install ansible
cd ansible
ansible-galaxy collection install -r requirements.yml
cp inventory.example.ini inventory.ini                  # the box's address and your user
mkdir -p group_vars/all
cp group_vars/all.example.yml group_vars/all/main.yml   # every setting, explained in the file
# if you already have group_vars/all.yml:  mv group_vars/all.yml group_vars/all/main.yml
ssh-copy-id <you>@<box address>
```

Both copies are gitignored.

**The GitHub token** (needed to clone private repos: `yeti-assistant`, and `homelab-new` if nothing is
restored) is never kept in a plain file. Make a **fine-grained** token (GitHub → Settings → Developer
settings → Fine-grained tokens): only those repositories, **Contents: Read-only**, expiry **7 days**.
Then put it in an Ansible Vault, which asks you for a password of your choice:

```bash
ansible-vault create group_vars/all/vault.yml     # one line:  github_token: github_pat_...
```

While `vault.yml` exists, **every** `ansible-playbook` command below needs `--ask-vault-pass` (also
`--check` and single stacks). Once the repos are cloned you can delete the file instead.

On the box, format the 2 TB disk **only if it has no backup on it yet**
(the playbook never formats anything), and put its UUID in `group_vars/all/main.yml`:

```bash
lsblk -o NAME,SIZE,MODEL,FSTYPE,LABEL       # find it: label "data" if backup.sh already used it
# ONLY an empty, new disk (this erases it):  sudo mkfs.ext4 -L data /dev/nvme1n1
sudo blkid -s UUID -o value /dev/nvme1n1
```

## First run: over the home network

Tailscale isn't up yet, so `inventory.ini` has the box's LAN address, and `home_lan_cidr` must be the
network you are on (the playbook refuses to turn the firewall on otherwise).

```bash
ansible-playbook site.yml --ask-become-pass --ask-vault-pass --skip-tags stacks
```

With `restore_from: /mnt/data/rebuild` this copies `~/homelab`, `~/volumes`, `~/vault`, `~/projects`,
the user's systemd units and the named volumes back, into empty places only, and puts Tailscale's
identity in place before it first starts. `/mnt/data/rebuild` stays.

It also moves Immich's library to `~/immich` (the 1 TB disk) and keeps the old one as
`/mnt/data/backups/immich-library`, and sets `UPLOAD_LOCATION` in the restored `docker/immich/.env`.

Then, on the box:

```bash
cp -rn /mnt/data/rebuild/home/.ssh/. ~/.ssh/                # your old keys, if you want them (GitHub)
cp -n /mnt/data/rebuild/home/.gitconfig ~/
cd ~/homelab && git fetch && git checkout main && git pull --ff-only    # the restored checkout is the old system's
tailscale status          # if it isn't logged in: sudo tailscale up --advertise-tags=tag:k8plus
```

If git refuses the checkout because of files you fetched on Fedora, `git stash -u` first.

If `tailscale status` says the state store failed to initialize (Fedora sealed it with the TPM chip),
start it clean and log in again:

```bash
sudo mv /var/lib/tailscale/tailscaled.state /var/lib/tailscale/tailscaled.state.old
sudo systemctl restart tailscaled
sudo tailscale up --advertise-tags=tag:k8plus
```

The repos are cloned once, on the first run that finds them missing, so that run needs the vault.
Leave out `--ask-vault-pass` if you made none (public repos). A clone that fails shows only
"censored" (the token must not be printed): check the token's repositories, its expiry and the branch.

The playbook also installs the **nightly copies** (`nightly_copies` tag): at 03:45, SQLite's own copy
of every database, a tar of every named volume and the new photos, under `/mnt/data/backups`. After changing
`host/nightly-copies/`, run `--tags nightly_copies` again.

After the first run on a fresh box, reboot it (`sudo reboot`): the user's timers only see the new
`docker` group after that.

## Stacks, over Tailscale

Change `ansible_host` in `inventory.ini` to the box's Tailscale name. Bring stacks up one at a time
(each tag is a stack in `scripts/rebuild/stacks.txt`), or all of them:

```bash
ansible-playbook site.yml --ask-become-pass --tags postgres
ansible-playbook site.yml --ask-become-pass --tags immich
ansible-playbook site.yml --ask-become-pass --tags stacks
```

**Optional stacks:** `shotlisted`, `wardrobe` and `twogether-ai` (any stack that builds from a clone in
`~/projects`). If the clone or the `.env` is missing, the run warns, names what is missing and the
command to start it later, and carries on. Every other failure still stops the run. `twogether-ai` is
newer than the Fedora backup, so a restore brings no `.env` for it: set it up afterwards (main README,
"TwoGether AI worker").

Each waits until its containers are healthy, and names itself if they aren't. They need their `.env`
files (restored, or `python3 scripts/make-env.py` on the box); `python3 scripts/env-missing.py` there
lists any file or key that is missing, which a restore from an older checkout can leave. Without a restore, do the README's
one-time steps first (Mosquitto's password file, livesync-bridge's config, the models).

## Afterwards

- `ansible-playbook site.yml --ask-become-pass --check --diff` shows what would change. `restore` and
  `stacks` are skipped in check mode.
- A second run changes nothing (unless Ubuntu has new updates).
- **Moved to another network** (India → Dublin): set `home_lan_cidr` and run `--tags firewall` over
  Tailscale. Old rules stay; remove them with `sudo ufw status numbered` / `sudo ufw delete <n>`.
- The Mac will refuse the box once its SSH host key changes: after the reinstall, and again after a run
  with `restore_ssh_host_keys: true` (which puts Fedora's keys back). `ssh-keygen -R <box address>`.
- Docker starts only when `/mnt/data` is mounted. If the data disk dies, the containers stay down
  (rather than writing onto the system disk).

# Setting up the box with Ansible

Run from the Mac, against a fresh **Ubuntu Server 26.04 LTS** with OpenSSH on and the same username
as before. The whole rebuild (backup first) is in the main README, "Rebuilding the box".

## Once, on the Mac

```bash
brew install ansible
cd ansible
ansible-galaxy collection install -r requirements.yml
cp inventory.example.ini inventory.ini                  # the box's address and your user
cp group_vars/all.example.yml group_vars/all.yml        # every setting, explained in the file
ssh-copy-id <you>@<box address>
```

Both copies are gitignored. On the box, format the 2 TB disk **only if it has no backup on it yet**
(the playbook never formats anything), and put its UUID in `group_vars/all.yml`:

```bash
lsblk -o NAME,SIZE,MODEL,FSTYPE,LABEL       # find it: label "data" if backup.sh already used it
# ONLY an empty, new disk (this erases it):  sudo mkfs.ext4 -L data /dev/nvme1n1
sudo blkid -s UUID -o value /dev/nvme1n1
```

## First run: over the home network

Tailscale isn't up yet, so `inventory.ini` has the box's LAN address, and `home_lan_cidr` must be the
network you are on (the playbook refuses to turn the firewall on otherwise).

```bash
ansible-playbook site.yml --ask-become-pass --skip-tags stacks
```

With `restore_from: /mnt/data/rebuild` this copies `~/homelab`, `~/volumes`, `~/vault`, `~/projects`,
the user's systemd units and the named volumes back, into empty places only, and puts Tailscale's
identity in place before it first starts. `/mnt/data/rebuild` stays.

Then, on the box:

```bash
cp -rn /mnt/data/rebuild/home/.ssh/. ~/.ssh/                # your old keys, if you want them (GitHub)
cp -n /mnt/data/rebuild/home/.gitconfig ~/
cd ~/homelab && git fetch && git checkout ubuntu-rebuild    # the restored checkout is the old system's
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

Private GitHub repos (`homelab-new` without a restore, `yeti-assistant` always) need `github_token`
in `group_vars/all.yml` on the run that first clones them.

## Stacks, over Tailscale

Change `ansible_host` in `inventory.ini` to the box's Tailscale name. Bring stacks up one at a time
(each tag is a stack in `scripts/rebuild/stacks.txt`), or all of them:

```bash
ansible-playbook site.yml --ask-become-pass --tags postgres
ansible-playbook site.yml --ask-become-pass --tags immich
ansible-playbook site.yml --ask-become-pass --tags stacks
```

Each waits until its containers are healthy, and names itself if they aren't. They need their `.env`
files (restored, or `python3 scripts/make-env.py` on the box). Without a restore, do the README's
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

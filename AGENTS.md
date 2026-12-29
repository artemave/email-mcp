## Home Assistant access

The devcontainer has direct access to the Home Assistant instance that runs the email gateway add-ons:

- SSH: `ssh homeassistant.local` logs in as root to the Terminal & SSH add-on. The host config is in `/etc/ssh/ssh_config.d`; `~/.ssh` isn't involved.
- API: `http://homeassistant.local:8123/api/` with the header `Authorization: Bearer $(cat ~/.config/ha-token)`. Never print the token.

Both give full control of Home Assistant. Ask before changing anything beyond the email gateway add-ons.

If `homeassistant.local` is unreachable, the host has probably changed networks: ask the user to run the devcontainer's `up` again.

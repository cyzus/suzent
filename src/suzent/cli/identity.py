"""`suzent identity` — this device's keys and the user identity it belongs to."""

from __future__ import annotations

import typer

identity_app = typer.Typer(help="Show and manage your identity across devices")


def _fail(message: str) -> None:
    typer.echo(message, err=True)
    raise typer.Exit(1)


def _device_key(ref: str) -> str:
    """A roster device's key from its full key or its fingerprint."""
    from suzent.identity import keys
    from suzent.identity.store import get_identity_store

    signed = get_identity_store().roster()
    members = signed.body.devices if signed else []
    matches = [
        m.device_key
        for m in members
        if ref.lower() in (m.device_key, keys.fingerprint(m.device_key))
    ]
    if not matches:
        _fail(f"No linked device matches {ref}")
    return matches[0]


@identity_app.command("show")
def show() -> None:
    """Print this device's keys, the identity it belongs to, and its devices."""
    from suzent.config import USER_CONFIG_DIR
    from suzent.identity import keys
    from suzent.identity.device import get_device_identity
    from suzent.identity.store import get_identity_store
    from suzent.relay.e2e import RelayIdentity

    device = get_device_identity()
    typer.echo(f"  device key : {device.public_hex}")
    typer.echo(f"  fingerprint: {device.fingerprint}")

    relay_path = USER_CONFIG_DIR / "relay_identity.pem"
    if relay_path.exists():
        comms = RelayIdentity(relay_path).public
        binding = device.bind_comms_key(comms)
        valid = keys.verify(
            device.public_hex, keys.comms_binding_message(comms), binding
        )
        typer.echo(f"  relay key  : {comms.hex()[:32]}…")
        typer.echo(f"  binding    : {'valid' if valid else 'INVALID'}")
    else:
        typer.echo("  relay key  : none yet (created when the relay is first used)")

    signed = get_identity_store().roster()
    if signed is None:
        typer.echo("  identity   : none yet (run `suzent identity create`)")
        return
    body = signed.body
    hybrid = body.hybrid_id
    shown = hybrid[:16] if hybrid else keys.fingerprint(body.user_key)
    typer.echo(f"  identity   : {body.profile.name} ({shown})")
    if hybrid:
        typer.echo(f"  old id     : {keys.fingerprint(body.user_key)}")
    typer.echo(
        f"  roster     : version {body.version}{', post-quantum' if body.is_v2 else ''}"
    )
    for member in body.devices:
        marker = "*" if member.device_key == device.public_hex else " "
        notes = [member.preset]
        if member.can_link:
            notes.append("can link")
        if body.is_v2 and member.pq_key is None:
            notes.append("classical only")
        typer.echo(
            f"   {marker} {keys.fingerprint(member.device_key)}  {member.name}"
            f"  [{', '.join(notes)}]"
        )


@identity_app.command("create")
def create(
    name: str = typer.Option(..., "--name", help="Your display name"),
    device_name: str = typer.Option(None, "--device-name", help="Name for this device"),
) -> None:
    """Create your identity and print its 24-word recovery phrase."""
    from suzent.identity.roster import RosterError
    from suzent.identity.store import get_identity_store

    try:
        user = get_identity_store().create(name, device_name, post_quantum=True)
    except RosterError as exc:
        _fail(str(exc))
    typer.echo("Your recovery phrase. Write it down and keep it offline:\n")
    typer.echo(f"  {user.phrase}\n")
    typer.echo(
        "This is the only time it is shown; Suzent does not keep it. Anyone "
        "with these words can add devices as you."
    )


_REJOIN_NOTE = (
    "Your other devices that still hold this identity will ask you to take this "
    "computer back; agree there, then here in Settings → Identity."
)


@identity_app.command("restore")
def restore(
    name: str = typer.Option(..., "--name", help="Your display name"),
    device_name: str = typer.Option(None, "--device-name", help="Name for this device"),
) -> None:
    """Use an identity you already have, from its 24-word recovery phrase.

    The phrase can come from another Suzent or from enoxian.
    """
    from suzent.identity.rejoin import get_rejoin
    from suzent.identity.roster import RosterError
    from suzent.identity.store import get_identity_store

    words = typer.prompt("Recovery phrase", hide_input=True)
    try:
        user = get_identity_store().create(name, device_name, words)
    except (RosterError, ValueError) as exc:
        _fail(str(exc))
    get_rejoin().state.start()
    typer.echo(f"This device now belongs to {name} ({user.fingerprint})")
    typer.echo(_REJOIN_NOTE)


@identity_app.command("upgrade")
def upgrade() -> None:
    """Sign your device list with post-quantum signatures too.

    Needs your 24-word recovery phrase once. Devices that add others must run
    a Suzent that knows post-quantum keys first.
    """
    from suzent.identity.roster import RosterError
    from suzent.identity.store import UpgradeBlocked, get_identity_store

    words = typer.prompt("Recovery phrase", hide_input=True)
    try:
        signed = get_identity_store().upgrade(words)
    except UpgradeBlocked as exc:
        _fail(
            "Update Suzent on these devices first, then open it once: "
            + ", ".join(exc.names)
        )
    except (RosterError, ValueError) as exc:
        _fail(str(exc))
    body = signed.body
    typer.echo(f"Your identity is now post-quantum ({body.hybrid_id[:16]}).")
    classical = [d.name for d in body.devices if d.pq_key is None]
    if classical:
        typer.echo(
            "These devices keep classic signatures only and cannot add devices: "
            + ", ".join(classical)
        )


key_app = typer.Typer(help="Keep your identity on a YubiKey")
identity_app.add_typer(key_app, name="key")


def _card(serial: int | None):
    from suzent.identity import security_key

    return security_key.pick(security_key.list_cards(), serial)


@key_app.command("check")
def key_check() -> None:
    """Show the plugged-in YubiKeys and whether they hold your identity."""
    from suzent.identity import keys, security_key
    from suzent.identity.store import get_identity_store

    signed = get_identity_store().roster()
    user_key = signed.body.user_key if signed else None
    try:
        cards = security_key.list_cards()
    except security_key.SecurityKeyError as exc:
        _fail(str(exc))
    if not cards:
        _fail("No YubiKey found")
    for card in cards:
        status = card.status()
        holds = {
            "this": "holds this identity",
            "other": "holds another key",
            "empty": "signing slot empty",
        }[status.holds(user_key)]
        label = keys.fingerprint(status.user_key) if status.user_key else "-"
        support = "" if status.supported else " (cannot hold Ed25519 keys)"
        typer.echo(f"  {status.serial}  v{status.version}  {holds}  {label}{support}")


@key_app.command("write")
def key_write(
    serial: int = typer.Option(None, "--serial", help="Which YubiKey, if several"),
    overwrite: bool = typer.Option(
        False, "--overwrite", help="Replace a key already in the signing slot"
    ),
) -> None:
    """Put your identity on a YubiKey, from your recovery phrase."""
    from suzent.identity import security_key
    from suzent.identity.store import get_identity_store
    from suzent.identity.user import UserKey

    signed = get_identity_store().roster()
    words = typer.prompt("Recovery phrase", hide_input=True)
    admin_pin = typer.prompt("YubiKey admin PIN", hide_input=True)
    try:
        card = _card(serial)
        security_key.write_user_key(
            card,
            UserKey.from_phrase(words),
            admin_pin,
            signed.body.user_key if signed else None,
            overwrite=overwrite,
            name=signed.body.profile.name if signed else None,
        )
    except (security_key.SecurityKeyError, ValueError) as exc:
        _fail(str(exc))
    typer.echo(f"YubiKey {card.serial} now holds your identity. Signing needs a touch.")


@key_app.command("restore")
def key_restore(
    name: str = typer.Option(
        None, "--name", help="Your display name (default: the one on the YubiKey)"
    ),
    device_name: str = typer.Option(None, "--device-name", help="Name for this device"),
    serial: int = typer.Option(None, "--serial", help="Which YubiKey, if several"),
) -> None:
    """Restore your identity on this device with a YubiKey that holds it."""
    from suzent.identity import security_key
    from suzent.identity.rejoin import get_rejoin
    from suzent.identity.roster import RosterError
    from suzent.identity.store import get_identity_store

    store = get_identity_store()
    if store.roster() is not None:
        _fail("This device already belongs to an identity")
    pin = typer.prompt("YubiKey PIN", hide_input=True)
    typer.echo("Touch your YubiKey when it blinks…")
    try:
        card = _card(serial)
        name = name or card.status().name or "Me"
        user_key, link = security_key.attest(card, store.device.public_hex, pin)
        store.restore_from_link(user_key, link, name, device_name)
    except (security_key.SecurityKeyError, RosterError, ValueError) as exc:
        _fail(str(exc))
    get_rejoin().state.start()
    typer.echo(f"This device now belongs to {name}")
    typer.echo(_REJOIN_NOTE)


@identity_app.command("rename")
def rename(name: str = typer.Argument(..., help="Your new display name")) -> None:
    """Change the display name your devices show for you."""
    from suzent.identity.roster import RosterError
    from suzent.identity.store import get_identity_store

    try:
        get_identity_store().set_profile(name=name)
    except (RosterError, ValueError) as exc:
        _fail(str(exc))
    typer.echo(f"Display name is now {name}")


@identity_app.command("preset")
def preset(
    device: str = typer.Argument(..., help="Device fingerprint or key"),
    level: str = typer.Argument(..., help="full, chat or read"),
) -> None:
    """Change what a device may do on your other devices."""
    from suzent.identity.roster import RosterError
    from suzent.identity.store import get_identity_store

    if level not in ("full", "chat", "read"):
        _fail("Choose full, chat or read")
    try:
        get_identity_store().set_preset(_device_key(device), level)
    except (RosterError, ValueError) as exc:
        _fail(str(exc))
    typer.echo(f"Device is now {level}")


@identity_app.command("revoke")
def revoke(
    device: str = typer.Argument(..., help="Device fingerprint or key"),
    yes: bool = typer.Option(False, "--yes", help="Skip the confirmation"),
) -> None:
    """Remove a device from your identity for good."""
    from suzent.identity.roster import RosterError
    from suzent.identity.store import get_identity_store

    if not yes:
        typer.confirm("Revoking cannot be undone. Continue?", abort=True)
    try:
        get_identity_store().revoke(_device_key(device))
    except (RosterError, ValueError) as exc:
        _fail(str(exc))
    typer.echo("Revoked")

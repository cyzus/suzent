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
    typer.echo(
        f"  identity   : {body.profile.name} ({keys.fingerprint(body.user_key)})"
    )
    typer.echo(f"  roster     : version {body.version}")
    for member in body.devices:
        marker = "*" if member.device_key == device.public_hex else " "
        typer.echo(
            f"   {marker} {keys.fingerprint(member.device_key)}  {member.name}"
            f"  [{member.preset}{', can link' if member.can_link else ''}]"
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
        user = get_identity_store().create(name, device_name)
    except RosterError as exc:
        _fail(str(exc))
    typer.echo("Your recovery phrase. Write it down and keep it offline:\n")
    typer.echo(f"  {user.phrase}\n")
    typer.echo("Anyone with these words can add devices as you.")
    if typer.confirm("Have you written it down?", default=False):
        get_identity_store().forget_phrase()
        typer.echo("Removed from this device. Your written copy is the only one.")
    else:
        typer.echo(
            "It stays on this device until you run `suzent identity forget-phrase`."
        )


@identity_app.command("restore")
def restore(
    name: str = typer.Option(..., "--name", help="Your display name"),
    device_name: str = typer.Option(None, "--device-name", help="Name for this device"),
) -> None:
    """Use an identity you already have, from its 24-word recovery phrase.

    The phrase can come from another Suzent or from enoxian.
    """
    from suzent.identity.roster import RosterError
    from suzent.identity.store import get_identity_store

    words = typer.prompt("Recovery phrase", hide_input=True)
    try:
        user = get_identity_store().create(name, device_name, words)
    except (RosterError, ValueError) as exc:
        _fail(str(exc))
    typer.echo(f"This device now belongs to {name} ({user.fingerprint})")


@identity_app.command("phrase")
def phrase() -> None:
    """Show the recovery phrase again, if this device still keeps it."""
    from suzent.identity.store import get_identity_store

    words = get_identity_store().phrase()
    if words is None:
        _fail("This device does not keep the recovery phrase.")
    typer.echo(words)


@identity_app.command("forget-phrase")
def forget_phrase(
    yes: bool = typer.Option(False, "--yes", help="Skip the confirmation"),
) -> None:
    """Remove the recovery phrase from this device."""
    from suzent.identity.store import get_identity_store

    if not yes:
        typer.confirm("Have you written the phrase down somewhere safe?", abort=True)
    get_identity_store().forget_phrase()
    typer.echo("Removed. Only your written copy can recover the identity now.")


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

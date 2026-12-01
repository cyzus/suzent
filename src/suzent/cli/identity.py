"""`suzent identity` — this device's identity keys."""

from __future__ import annotations

import typer

identity_app = typer.Typer(help="Show this device's identity keys")


@identity_app.command("show")
def show() -> None:
    """Print this device's public key and the relay key it vouches for."""
    from suzent.config import USER_CONFIG_DIR
    from suzent.identity import keys
    from suzent.identity.device import get_device_identity
    from suzent.relay.e2e import RelayIdentity

    device = get_device_identity()
    typer.echo(f"  device key : {device.public_hex}")
    typer.echo(f"  fingerprint: {device.fingerprint}")

    relay_path = USER_CONFIG_DIR / "relay_identity.pem"
    if not relay_path.exists():
        typer.echo("  relay key  : none yet (created when the relay is first used)")
        return
    comms = RelayIdentity(relay_path).public
    binding = device.bind_comms_key(comms)
    valid = keys.verify(device.public_hex, keys.comms_binding_message(comms), binding)
    typer.echo(f"  relay key  : {comms.hex()[:32]}…")
    typer.echo(f"  binding    : {'valid' if valid else 'INVALID'}")

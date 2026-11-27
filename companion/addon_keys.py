"""0.74.26: the public half of our addon signing key (Ed25519). The private half never leaves the build machine
(kept offline by the maintainer, never in the repository) - tools/deploy/build_dev_addon.py signs with it."""
PUBLIC = bytes.fromhex("46272d75ca75746c7cb0ec78498bd26022d958c565f232c01f870ec34b39c6d3")

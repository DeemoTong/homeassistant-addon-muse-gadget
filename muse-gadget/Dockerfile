# Modified in the DeemoTong v1.3.2 fork of Josh Archer's Muse Gadget add-on.
# Debian 13 ships OpenSSL 3.5, so the Muse SDK's TLS to api.muse.ai offers the hybrid
# post-quantum key exchange X25519MLKEM768 first. Debian 12 has OpenSSL 3.0, which has none.
FROM debian:trixie-slim

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app

# Install system dependencies including BlueZ, D-Bus, and Python bindings
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 \
    python3-pip \
    python3-venv \
    python3-dbus \
    python3-gi \
    bluez \
    curl \
    jq \
    git \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Create unprivileged muse user for safe command execution
RUN useradd -m -s /bin/bash muse

# Install Meta Muse Gadget Linux SDK, pinned to a known commit: ha_bridge.py
# and ble_patch.py hook SDK internals, so upgrades must be deliberate.
ARG MUSE_SDK_REF=440e06ff7122a902e552e0590cbfcf093881b34c
RUN pip3 install --break-system-packages \
    "git+https://github.com/facebookincubator/muse-gadget-sdk.git@${MUSE_SDK_REF}#subdirectory=linux" \
    "websockets==15.0.1"

# Add-on version, passed by the Home Assistant Supervisor at build time
ARG BUILD_VERSION=dev
ENV MUSE_ADDON_VERSION=${BUILD_VERSION}

WORKDIR /app

# Copy add-on logic and scripts
COPY ble_patch.py /app/ble_patch.py
COPY ha_bridge.py /app/ha_bridge.py
COPY entrypoint.py /app/entrypoint.py
COPY ha-ctl /usr/local/bin/ha-ctl
COPY muse-notify /usr/local/bin/muse-notify

RUN chmod +x /app/entrypoint.py /usr/local/bin/ha-ctl /usr/local/bin/muse-notify \
    && mkdir -p /data \
    && chown -R muse:muse /data

EXPOSE 8099

ENTRYPOINT ["python3", "-u", "/app/entrypoint.py"]

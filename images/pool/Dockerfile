# SatoshiCortex — der Mining-Pool fuer Solo-Mining an der eigenen Node.
#
# pool_sv2 aus dem Stratum-V2-Projekt (stratum-mining/sv2-apps, MIT oder
# Apache-2.0): er holt seine Blockvorlagen ueber einen Socket bei DIESER Node,
# verteilt sie verschluesselt an die Miner im Heimnetz und reicht einen
# gefundenen Block dort ein. Warum er und nicht public-pool (bis 1.12.0) oder
# ckpool: app/backend/satcortex/mining.py.
#
# Kein fremdes Abbild: wir bauen aus einem festgenagelten Commit. Der
# Commit-Hash ist der Anker -- git prueft beim Holen, dass Inhalt und Hash
# zusammenpassen, und der Bau bricht ab, wenn etwas anderes ankommt. Die
# Rust-Pakete kommen mit "--locked" aus Cargo.lock, jedes mit seiner
# sha256-Pruefsumme. Den Cap'n-Proto-Uebersetzer bringt Debian mit, von apt
# gegen den Archivschluessel geprueft.

# So steht es in rust-toolchain.toml des Commits unten.
ARG RUST_ABBILD=rust:1.88.0-slim-trixie

# BUILDPLATFORM, nicht die Zielplattform: uebersetzt wird immer auf dem
# Rechner, der baut, und fuer ARM eben dorthin. Unter QEMU dauerte derselbe
# Bau ein Vielfaches.
FROM --platform=$BUILDPLATFORM ${RUST_ABBILD} AS bau
ARG TARGETARCH

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# Commit von stratum-mining/sv2-apps: Fassung 0.10.0, die juengste am
# 01.01.2027. Spricht mit Bitcoin Core 30.2 bis 32.
ARG SV2_APPS_COMMIT=e7f6e52c56c96d62fa1a6be75800e3db23ed53cb

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates git capnproto libcapnp-dev \
        gcc-x86-64-linux-gnu libc6-dev-amd64-cross \
        gcc-aarch64-linux-gnu libc6-dev-arm64-cross \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /bau
RUN git init -q sv2-apps \
    && git -C sv2-apps remote add origin \
         https://github.com/stratum-mining/sv2-apps.git \
    && git -C sv2-apps fetch -q --depth 1 origin "${SV2_APPS_COMMIT}" \
    && git -C sv2-apps checkout -q FETCH_HEAD \
    && test "$(git -C sv2-apps rev-parse HEAD)" = "${SV2_APPS_COMMIT}" \
    && echo "sv2-apps ${SV2_APPS_COMMIT}"

# Unsere Korrekturen. Warum es jede einzelne gibt, steht oben in der Datei;
# gemessen werden sie in app/backend/tests/test_mining_stapel.py. "git apply"
# bricht ab, wenn eine nicht genau passt: wer den Commit oben anhebt, merkt
# also hier, was das Projekt inzwischen selbst geaendert hat.
COPY images/pool/patches/ /bau/patches/
RUN for korrektur in /bau/patches/*.patch; do \
         git -C sv2-apps apply --verbose "${korrektur}" || exit 1; \
       done

WORKDIR /bau/sv2-apps
# Das Rust dieses Abbilds ist schon das richtige. Ohne die Zeile lueden rustup
# und rust-toolchain.toml rustfmt, clippy und rust-analyzer nach, die hier
# niemand braucht.
#
# Ob das Programm laeuft, prueft erst die fertige Stufe unten: hier laege es
# womoeglich fuer einen anderen Prozessor.
ENV RUSTUP_TOOLCHAIN=1.88.0 \
    CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=x86_64-linux-gnu-gcc \
    CARGO_TARGET_AARCH64_UNKNOWN_LINUX_GNU_LINKER=aarch64-linux-gnu-gcc
RUN case "${TARGETARCH}" in \
      amd64) ziel=x86_64  ;; \
      arm64) ziel=aarch64 ;; \
      *) echo "Fuer '${TARGETARCH}' ist hier nichts vorgesehen." >&2; exit 1 ;; \
    esac \
    && rustup target add "${ziel}-unknown-linux-gnu" \
    && cargo build --release --locked -p pool_sv2 \
         --target "${ziel}-unknown-linux-gnu" \
    && mkdir -p /out/licenses/pakete \
    && "${ziel}-linux-gnu-strip" -o /out/pool_sv2 \
         "target/${ziel}-unknown-linux-gnu/release/pool_sv2"

# Die Lizenztexte: der des Projekts und die aller Pakete, die in dem einen
# Programm stecken. MIT und Apache-2.0 verlangen, dass der Text mitgeht.
RUN cp LICENSE.md LICENSE-MIT LICENSE-APACHE /out/licenses/ \
    && echo "${SV2_APPS_COMMIT}" > /out/licenses/COMMIT \
    && cp -r /bau/patches /out/licenses/patches
# Ein eigener Schritt, damit "cp --parents" kurze Pfade schreibt: darunter
# liegt je Paketquelle ein Ordner, darin je Paket einer.
WORKDIR /usr/local/cargo/registry/src
RUN find . -mindepth 3 -maxdepth 3 -type f \
         \( -iname 'LICENSE*' -o -iname 'LICENCE*' -o -iname 'COPYING*' \
            -o -iname 'NOTICE*' -o -iname 'UNLICENSE*' \) \
         -exec cp --parents {} /out/licenses/pakete/ \; \
    && test "$(find /out/licenses/pakete -type f | wc -l)" -gt 100


FROM debian:trixie-slim

LABEL org.opencontainers.image.title="satcortex-pool" \
      org.opencontainers.image.description="Solo-Mining an der eigenen Node mit Stratum V2: pool_sv2 aus einem festgenagelten Commit gebaut, mit eigenen Korrekturen" \
      org.opencontainers.image.licenses="(MIT OR Apache-2.0) AND Apache-2.0" \
      org.opencontainers.image.source="https://github.com/IkarusMK/satoshicortex"

COPY --from=bau /out/pool_sv2  /usr/local/bin/pool_sv2
COPY --from=bau /out/licenses/ /usr/share/licenses/sv2-apps/
RUN mkdir -p /fast && pool_sv2 --version

# --chmod ist hier Pflicht, nicht Stil: das Ausfuehrungsrecht ueberlebt weder
# ein ZIP-Archiv von GitHub noch eine Uebertragung per SMB.
COPY --chmod=0755 images/common/entrypoint.sh /usr/local/bin/entrypoint.sh
COPY --chmod=0755 images/common/gesund.sh     /usr/local/bin/gesund.sh

USER 1000:1000

# 3333 Stratum (nach aussen auf MINING_PORT), 3334 die Auskunft des Pools --
# nur im Compose-Netz, nur die Anwendung fragt dort.
EXPOSE 3333 3334

# Gefragt wird die Auskunft und nicht der Stratum-Port: dort waere jede
# Nachfrage ein Miner, der die Verbindung abbricht, und stuende im Protokoll.
HEALTHCHECK --interval=60s --timeout=10s --start-period=60s --retries=3 \
  CMD gesund.sh pool bash -c ': < /dev/tcp/127.0.0.1/3334' || exit 1

ENTRYPOINT ["entrypoint.sh", "pool", "pool_sv2", "-c", "/fast/config/pool.conf"]

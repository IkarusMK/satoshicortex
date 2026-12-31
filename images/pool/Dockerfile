# SatoshiCortex — Mining-Dienst fuer Solo-Mining an der eigenen Node.
#
# public-pool (benjamin-wilson/public-pool, GPL-3.0): ein Stratum-Server, der
# seine Blockvorlagen bei DIESER Node holt und einen gefundenen Block dort
# einreicht. Warum public-pool und nicht ckpool: app/backend/satcortex/mining.py.
#
# Kein fremdes Image: public-pool veroeffentlicht weder Releases noch ein
# gepflegtes Abbild (nachgesehen am 05.12.2026: keine Tags, Docker Hub leer).
# Wir bauen aus einem festgenagelten Commit. Der Commit-Hash ist der Anker:
# git prueft beim Holen, dass Inhalt und Hash zusammenpassen, und der Bau
# bricht ab, wenn etwas anderes ankommt.
#
# Die npm-Pakete kommen ueber "npm ci" aus package-lock.json, jedes mit seiner
# sha512-Pruefsumme -- und OHNE ein einziges fremdes Installationsskript
# (--ignore-scripts). Die beiden nativen Module baut node-gyp hier
# ausdruecklich, gegen die Bibliotheken aus Debian, von apt gegen den
# Archivschluessel geprueft. Ihre eigenen Installationsskripte luden sonst
# Quellen oder fertige Binaerdateien, die keine Pruefsumme deckt:
#   zeromq   bringt fertige .node-Dateien mit (prebuilds/) und laedt sonst
#            libzmq als Quell-Archiv nach (script/build.js); zmq_shared=true
#            linkt stattdessen gegen libzmq (binding.gyp, v6.0.0-beta.19).
#   sqlite3  laedt sonst eine fertige .node-Datei (prebuild-install);
#            sqlite=/usr baut gegen libsqlite3 (binding.gyp, v5.1.7).
# Und node-gyp nimmt die Header aus dem Node-Abbild (nodedir), statt sie von
# nodejs.org zu holen.

ARG NODE_ABBILD=node:24-trixie-slim

FROM ${NODE_ABBILD} AS bau

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# Commit von benjamin-wilson/public-pool, master vom 05.06.2026
# ("Sync package lock for Node 24") -- der juengste am 05.12.2026.
ARG PUBLIC_POOL_COMMIT=96a9202c11de2c6fc8d41155e2e779912a476dc7

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates git python3 make g++ pkg-config \
        libzmq3-dev libsqlite3-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /bau
RUN git init -q public-pool \
    && git -C public-pool remote add origin \
         https://github.com/benjamin-wilson/public-pool.git \
    && git -C public-pool fetch -q --depth 1 origin "${PUBLIC_POOL_COMMIT}" \
    && git -C public-pool checkout -q FETCH_HEAD \
    && test "$(git -C public-pool rev-parse HEAD)" = "${PUBLIC_POOL_COMMIT}" \
    && echo "public-pool ${PUBLIC_POOL_COMMIT}"

# Der Quelltext genau dieses Commits geht mit ins Abbild. public-pool steht
# unter der GPL-3.0: wer das Abbild weitergibt, gibt den Quelltext mit -- und
# das soll nicht davon abhaengen, dass der Commit auf GitHub stehen bleibt.
# Unsere Bauanleitung dazu ist dieses Dockerfile im Repository.
RUN git -C public-pool archive --format=tar.gz --prefix=public-pool/ \
        -o "/bau/public-pool-${PUBLIC_POOL_COMMIT}.tar.gz" HEAD \
    && echo "${PUBLIC_POOL_COMMIT}" > /bau/COMMIT

# Unsere Korrekturen an public-pool (31.12.2026). DER BEFUND: beim Durchspielen
# mit vollen Bloecken und mit Stoerungen konnte ein gefundener Block verloren
# gehen -- wenn die Verbindung zum Miner im selben Augenblick abriss, wenn
# bitcoind gerade neu startete oder wenn er einen neuen Block zu spaet meldete.
# Warum es jede einzelne gibt, steht oben in der jeweiligen Datei; gemessen
# werden sie in app/backend/tests/test_mining_stapel.py. Upstream gab es an
# diesem Tag keinen juengeren Commit.
#
# "git apply" bricht ab, wenn eine nicht genau passt. Wer den Commit oben
# anhebt, merkt also hier, was Upstream inzwischen selbst geaendert hat.
# Die Dateien gehen neben dem Quelltext mit ins Abbild (GPL-3.0, Abschnitt 5:
# Aenderungen kenntlich machen, mit Datum).
COPY images/pool/patches/ /bau/patches/
RUN for korrektur in /bau/patches/*.patch; do \
         git -C public-pool apply --verbose "${korrektur}" || exit 1; \
       done

WORKDIR /bau/public-pool
ENV npm_config_update_notifier=false

# Ganz installieren (TypeScript braucht die Entwicklungspakete) und bauen,
# spaeter nur behalten, was zur Laufzeit gebraucht wird. Kein fremdes
# Installationsskript laeuft: das postinstall von public-pool selbst ist
# patch-package, und public-pool bringt dafuer keine Patches mit ("No patch
# files found"). Unsere eigenen sind oben schon eingespielt.
RUN npm ci --ignore-scripts --no-audit --no-fund \
    && npm run build \
    && test -f dist/main.js

# Die beiden nativen Module, gebaut mit dem node-gyp, das npm mitbringt.
# Zuerst fliegen die fertigen .node-Dateien von zeromq raus -- geladen werden
# kann danach nur, was hier entsteht.
#
# Warum nicht ueber npm: das npm im Node-24-Abbild fuehrt Installations-
# skripte nur mit Freigabe aus (allowScripts), und auch freigegeben baute
# zeromqs eigenes
# Skript in der CI am 05.12.2026 nichts -- ohne eine Zeile Ausgabe. Hier steht
# jeder Schritt im Bauprotokoll.
RUN gyp=/usr/local/lib/node_modules/npm/node_modules/node-gyp/bin/node-gyp.js \
    && test -f "${gyp}" \
    && rm -rf node_modules/zeromq/prebuilds \
    && node "${gyp}" rebuild --directory=node_modules/zeromq \
         --nodedir=/usr/local --zmq_shared=true \
    && node "${gyp}" rebuild --directory=node_modules/sqlite3 \
         --nodedir=/usr/local --sqlite=/usr \
    && npm prune --omit=dev --ignore-scripts --no-audit --no-fund

# Laden die nativen Module wirklich -- und sind es die hier gebauten, gegen
# die Bibliotheken aus Debian? Neben build/Release darf in beiden Paketen
# keine einzige .node-Datei liegen.
RUN node -e "require('zeromq'); require('sqlite3'); console.log('native Module laden')" \
    && for paar in zeromq:libzmq sqlite3:libsqlite3; do \
         modul="${paar%%:*}"; bibliothek="${paar##*:}"; \
         datei="$(find "node_modules/${modul}/build/Release" -maxdepth 1 -name '*.node' | head -1)"; \
         test -n "${datei}" || { echo "${modul}: nicht selbst gebaut" >&2; exit 1; }; \
         fremd="$(find "node_modules/${modul}" -name '*.node' -not -path "node_modules/${modul}/build/Release/*")"; \
         test -z "${fremd}" || { echo "${modul}: fremde .node-Datei: ${fremd}" >&2; exit 1; }; \
         ldd "${datei}" | grep -q "${bibliothek}\.so" \
           || { echo "${modul}: nicht gegen ${bibliothek} aus Debian gebaut" >&2; exit 1; }; \
         echo "${modul}: ${datei} -> $(ldd "${datei}" | grep "${bibliothek}\.so")"; \
       done


FROM ${NODE_ABBILD}

LABEL org.opencontainers.image.title="satcortex-pool" \
      org.opencontainers.image.description="public-pool fuer Solo-Mining an der eigenen Node, aus einem festgenagelten Commit gebaut, mit eigenen Korrekturen" \
      org.opencontainers.image.licenses="GPL-3.0-only AND Apache-2.0" \
      org.opencontainers.image.source="https://github.com/IkarusMK/satoshicortex"

# Zur Laufzeit nur die beiden Bibliotheken. npm, npx, corepack und yarn
# fliegen raus: hier wird nichts installiert, und was nicht da ist, kann
# niemand missbrauchen.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libzmq5 libsqlite3-0 \
    && rm -rf /var/lib/apt/lists/* \
    && rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack \
              /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
              /usr/local/bin/yarn /usr/local/bin/yarnpkg /opt/yarn-* \
    && mkdir -p /usr/share/licenses/public-pool /fast

WORKDIR /opt/public-pool
COPY --from=bau /bau/public-pool/dist         ./dist
COPY --from=bau /bau/public-pool/node_modules ./node_modules
COPY --from=bau /bau/public-pool/package.json ./package.json
COPY --from=bau /bau/public-pool/LICENSE.txt  /usr/share/licenses/public-pool/LICENSE.txt
COPY --from=bau /bau/public-pool-*.tar.gz /bau/COMMIT /usr/share/licenses/public-pool/
COPY --from=bau /bau/patches /usr/share/licenses/public-pool/patches

# public-pool liest seine Einstellungen aus ./.env (@nestjs/config) und legt
# seine Datenbank unter ./DB an (app.module.ts). Beides zeigt auf das Volume:
# die .env schreibt die Anwendung (mining.baue_conf), die Datenbank ueberlebt
# Updates. Das Dateisystem des Containers bleibt schreibgeschuetzt.
RUN ln -s /fast/config/pool.conf .env \
    && ln -s /fast/pool DB

# --chmod ist hier Pflicht, nicht Stil: das Ausfuehrungsrecht ueberlebt weder
# ein ZIP-Archiv von GitHub noch eine Uebertragung per SMB.
COPY --chmod=0755 images/common/entrypoint.sh /usr/local/bin/entrypoint.sh
COPY --chmod=0755 images/common/gesund.sh     /usr/local/bin/gesund.sh

USER 1000:1000

# 3333 Stratum (nach aussen auf MINING_PORT), 3334 die Schnittstelle von
# public-pool -- nur im Compose-Netz, nur die Anwendung fragt dort.
EXPOSE 3333 3334

HEALTHCHECK --interval=60s --timeout=10s --start-period=60s --retries=3 \
  CMD gesund.sh pool node -e "require('net').connect(3333,'127.0.0.1').on('connect',()=>process.exit(0)).on('error',()=>process.exit(1))" || exit 1

ENTRYPOINT ["entrypoint.sh", "pool", "node", "dist/main"]

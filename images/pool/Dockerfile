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
# sha512-Pruefsumme. Die beiden nativen Module binden die Bibliotheken aus
# Debian ein -- von apt gegen den Archivschluessel geprueft -- statt beim Bauen
# Quellen oder fertige Binaerdateien von GitHub zu laden, die keine
# Pruefsumme deckt:
#   zeromq   laedt sonst libzmq als Quell-Archiv nach (script/build.js);
#            npm_config_zmq_shared=true schaltet das ab (binding.gyp).
#   sqlite3  laedt sonst eine fertige .node-Datei (prebuild-install);
#            build_from_source und sqlite=/usr bauen gegen libsqlite3.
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

WORKDIR /bau/public-pool
ENV npm_config_nodedir=/usr/local \
    npm_config_zmq_shared=true \
    npm_config_build_from_source=true \
    npm_config_sqlite=/usr \
    npm_config_update_notifier=false

# npm fuehrt die Installationsskripte fremder Pakete nur noch aus, wenn sie
# freigegeben sind (allowScripts, npm/rfcs#868). Gemessen in der CI am
# 05.12.2026: ohne Freigabe wurden zeromq und sqlite3 gar nicht gebaut, und
# erst die Pruefung unten fiel darueber. Freigegeben werden genau diese
# beiden, auf die Version aus der package-lock.json festgenagelt -- alle
# anderen (etwa das postinstall von @nestjs/core) bleiben gesperrt. Ueber die
# .npmrc, weil npm "--allow-scripts" bei "npm ci" im Projekt ablehnt; und
# angehaengt, weil public-pool dort schon "omit=optional" mitbringt.
#
# Ganz bauen (TypeScript braucht die Entwicklungspakete), dann nur das
# behalten, was zur Laufzeit gebraucht wird.
RUN printf '\nallow-scripts=sqlite3@5.1.7,zeromq@6.0.0-beta.19\n' >> .npmrc \
    && npm ci --no-audit --no-fund \
    && npm run build \
    && npm prune --omit=dev --no-audit --no-fund \
    && test -f dist/main.js

# Laden die nativen Module wirklich -- und sind sie gegen die Bibliotheken aus
# Debian gebaut? zeromq bringt fuer amd64 auch eine fertige .node-Datei mit
# (prebuilds/); geladen wird aber die selbst gebaute unter build/, und genau
# die wird hier geprueft.
RUN node -e "require('zeromq'); require('sqlite3'); console.log('native Module laden')" \
    && for paar in zeromq:libzmq sqlite3:libsqlite3; do \
         modul="${paar%%:*}"; bibliothek="${paar##*:}"; \
         datei="$(find "node_modules/${modul}/build" -name '*.node' | head -1)"; \
         test -n "${datei}" || { echo "${modul}: nicht selbst gebaut" >&2; exit 1; }; \
         ldd "${datei}" | grep -q "${bibliothek}\.so" \
           || { echo "${modul}: nicht gegen ${bibliothek} aus Debian gebaut" >&2; exit 1; }; \
         echo "${modul}: ${datei} -> $(ldd "${datei}" | grep "${bibliothek}\.so")"; \
       done


FROM ${NODE_ABBILD}

LABEL org.opencontainers.image.title="satcortex-pool" \
      org.opencontainers.image.description="public-pool fuer Solo-Mining an der eigenen Node, aus einem festgenagelten Commit gebaut" \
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

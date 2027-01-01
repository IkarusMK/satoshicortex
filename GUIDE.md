# SatoshiCortex — Internals

Two parts. First **the path from nothing to a running node** — in the order you
actually walk it. Then the internals: what happens under the hood along the
way, for anyone who wants to know exactly or wants to change something.

One thing to get straight up front: the setup wizard in the web interface only
takes over from phase 4 onwards. Everything before that — folders, `.env`,
`docker compose up` — it cannot guide you through, because at that point it is
not running yet. That is precisely why it is written down here.

## From nothing to a running node

### Phase 1 — Prepare the NAS

**1. Create the five folders by hand.** Below your two mount points:

    <DATA_BULK>/blocks
    <DATA_BULK>/coreindex
    <DATA_FAST>/bitcoind
    <DATA_FAST>/tor
    <DATA_FAST>/config

NAS interfaces check whether every bind-mount path exists when the project is
created, and refuse to start otherwise — the wizard never gets the chance to
create them itself. **Not at the volume root**, and all of them must be owned
by **UID 1000**. Details under *Create bind mounts beforehand*.

**2. Check that the ports are free.**

    sudo ss -tlnp | grep -E ':(3333|8333|9735)\b'

**4080 is mempool.space's default port** — which is why the default here is
3333. Details under *Spotting occupied ports*.

**3. Only ONE compose file in the project folder.** Otherwise the wrong one is
deployed silently. Details in the next section.

### Phase 2 — Fill in the .env

**4.** `cp example.env .env` — a dozen values, that is all you set by hand.

**5. Service identity.** `PUID=1000`, `PGID=1000` — **on UGREEN and Synology
`PGID=10` belongs here**, because both keep users in the group `users` with
GID 10.

**6. The two storage locations.** `DATA_BULK` large and slow, `DATA_FAST` small
and fast. The defaults sit in the same folder and therefore on the same disk —
fine for a first try, but on a NAS with an HDD and an SSD you are throwing the
split away.

**7. Ports and resource limits.** `WEBUI_PORT=3333`, `BITCOIN_P2P_PORT=8333`,
`LIGHTNING_P2P_PORT=9735`. **No CPU value may exceed your core count** —
otherwise the container will not even start. Details under *CPU limits and core
count*.

**8. Leave the versions alone.** Pinned does not mean frozen: you decide when
an update is applied. Details under *Applying a new version*.

**The container network likewise.** `NETWORK_PREFIX=10.83.33` — the services
get fixed addresses inside it, and Tor forwards connections arriving at your
.onion addresses to exactly those. Change it only if `docker compose up`
reports *"Pool overlaps with other one on this address space"*: then another
network on your machine already occupies that range. Details under *The
container network*.

### Phase 3 — Start

**9.** `docker compose up -d`. All five containers start immediately — and
**wait** for their configuration. How that works is described under *How the
services are started*.

**10.** Open `http://<your-server>:3333` in a browser.

### Phase 4 — The wizard

**11. Click through it.** Seven steps, details under *The wizard, step by
step*.

**12. Step 5 needs two things**, not one: the release in the wizard **and**
`RPC_BIND=0.0.0.0` in the `.env`.

### Phase 5 — At the router

**13. Two port forwards**, IPv4 and IPv6: **8333** (Bitcoin) and **9735**
(Lightning). Without them the node only takes, and it is a dead end in the
Lightning graph. The wizard measures live whether anyone reaches you from
outside.

Optionally a third: **9911** for the watchtower. With Tor it is not needed —
Tor offers the tower under its own .onion address. Forward it only if you want
to offer the tower on the clearnet as well; either way it is only announced in
"Tor and clearnet" mode.

**Over Tor no forward is needed at all.** Anyone choosing "Tor only" is
reachable for Bitcoin, Lightning and the watchtower without a single open port
— through the three .onion addresses Tor creates.

### Phase 6 — Waiting, and afterwards

**14. The initial sync runs in the background** — days to weeks. As long as the
block height is rising, it is working; under *Log → SatoshiCortex* a line with
height, percentage and speed appears every ten minutes.

**15. Set up Lightning once the chain is there.** The overview says so by
itself. `lnd` has been running the whole time, waiting — nothing to install
afterwards. Then comes the guided procedure with the **seed on paper**. What
happens next is described under *Running Lightning*.

---

From here on, the internals.

## Only ONE compose file in the project folder

Some NAS interfaces — UGOS for one — write their **own** `docker-compose.yaml`
into the project folder when deploying. If the shipped `docker-compose.yml`
sits next to it, that one wins: Docker searches in a fixed order, and `.yml`
comes before `.yaml`. The wrong file is then deployed — no error message, no
containers, no log.

So after uploading, either delete the shipped `docker-compose.yml` (the
interface writes its own anyway), or do not paste the contents through the
interface in the first place.

## The interface over HTTPS

Since 2026-11-15 the interface answers on **two** ports:

| Port | What | For |
|---|---|---|
| 3333 (`WEBUI_PORT`) | plain HTTP, exactly as before | your reverse proxy, the healthcheck |
| 3334 (`WEBUI_TLS_PORT`) | HTTPS with the node's own certificate | opening it directly on your home network |

Over plain HTTP everything you type crosses the network readable — your PIN,
the account password, the seed words when you create a wallet, a key for an
external wallet. Over 3334 it does not.

**The certificate** is made by the node itself on first start (EC P-256, ten
years) and kept in the configuration directory; the key is readable by the
application only. Nobody your browser knows has signed it, so the browser
warns **once**. Before you accept, compare the SHA-256 fingerprint: the
interface shows it in the hint at the top when you open it over plain HTTP,
and the start log prints it. Same fingerprint — accept; it stays the same
across restarts and updates.

**Names in the certificate.** It always covers `satcortex`, `localhost` and
`127.0.0.1`. For the browser to accept the name you type, add your NAS's
address or name to the `.env`:

    WEBUI_TLS_NAMES=192.168.1.20,nas.local

Changing the list makes a new certificate (and a new fingerprint). Without it
the browser additionally reports a name mismatch — the connection is still
encrypted.

**Behind a reverse proxy** nothing changes: it keeps talking to 3333, and the
proxy's own certificate is what your browser sees. With `TLS_EXTERN=true` the
interface knows that and shows no hint.

**Switching it off:** `WEBUI_TLS=off`. If you bring your own certificate with
`TLS_CERT`/`TLS_KEY`, it is used on both ports.

The hint about plain HTTP can be closed and stays closed in that browser. It
never blocks anything.

## Spotting occupied ports

If a container does not start, an occupied port is the most common reason. Some
NAS interfaces still show the port mapping even though the bind failed —
the failure then looks like a broken program.

What is really listening:

    sudo ss -tlnp | grep -E ':(3333|3334|8333|9735)\b'

And who owns a port:

    sudo docker ps -a --filter publish=3333

Known collision: **4080** is the default port of the mempool.space interface.
That is why the default for the web interface here is 3333 and not 4080.

## CPU limits and core count

None of the CPU values in the .env may exceed the machine's core count.
Otherwise the affected container will not start, and Docker only reports
"range of CPUs is from 0.01 to X, as there are only X CPUs available" — without
saying which setting it means. The defaults run on dual-core machines; on
larger ones you may raise them.

## Create bind mounts beforehand (NAS interfaces)

Compose interfaces on NAS systems — UGOS, Synology's Container Manager and
relatives — check whether every bind-mount path already exists when a project
is created, and refuse to start otherwise. On the command line this goes
unnoticed: there Docker creates missing folders itself.

The setup wizard would create the substructure by itself. On these interfaces
it never gets that far, because the check happens earlier. So create them
beforehand, below the two mount points from the .env:

    <DATA_BULK>/blocks
    <DATA_BULK>/coreindex
    <DATA_FAST>/bitcoind
    <DATA_FAST>/tor
    <DATA_FAST>/config

Also important is where these folders live: NOT directly at the volume root.
UGOS and Synology turn a folder there into a **shared folder**, which then
becomes visible on the network. So create them below an existing shared folder,
for example /volume1/docker/... instead of /volume1/...

All of them must be owned by **UID 1000** — the services run under that
identity. If you create them through the NAS file interface with your own user
account, that is usually correct by itself; if Docker creates them as root,
bitcoind cannot get in.

## How the services are started

On `docker compose up` all containers start immediately — but they **wait**.
Their configuration does not exist yet; it is created by the wizard.

Every service runs through `images/common/entrypoint.sh`:

1. Wait until `/config/<name>.conf` **and** `/config/<name>.ready` exist.
2. Remember the configuration's checksum, start the service.
3. A watcher observes the file. If it changes, it shuts the service down in an
   orderly fashion. Because of `restart: unless-stopped`, Docker starts it
   again — with the new values.
4. If the `.ready` file disappears, the service is switched off.

**Why this detour?** The obvious route would be to hand the application the
Docker socket. On a machine holding a Lightning wallet, a Docker socket is
equivalent to root. Steering through files costs a few more lines and avoids
exactly that risk.

The application reads the services' state directly from them — bitcoind over
RPC, LND over REST, Tor through its log and its SOCKS port; Tor has had no
control port at all. That is more meaningful than raw container logs
anyway.

## The wizard, step by step

Seven steps, and none of them assumes you know Bitcoin. Each one says what it
does — nothing is decided in the background.

| | Step | What you decide |
|---|---|---|
| 1 | **Welcome** | Nothing. What the node needs (space, two port forwards, time, bandwidth) and what it gives the network. |
| 2 | **Storage** | Nothing. The application looks at your two mount points, shows the free space and warns if it gets tight. |
| 3 | **Performance** | How much the node may take — frugal, balanced, full power. Plus the upload budget. On a NAS there is usually something else running. |
| 4 | **Network** | **The most important question: how visible your node is.** Tor only (anonymous, slower), Tor and clearnet (fast, your IP is public), or announce nothing at all. Below that the details: IPv4, IPv6, pausing Tor during the sync, your own address. |
| 5 | **Wallet software** | Whether your own wallet — including one with a hardware device — may use this node, and from which network. Default: off. |
| 6 | **Account** | Username and password for the interface, or sign-in through your OIDC provider. |
| 7 | **Done** | Nothing more. A summary, then the initial sync starts. |

All of these settings can be changed later under **Settings** — the wizard is
not a one-way street. Only one thing cannot: the Lightning wallet. It is
created once the chain is there, in its own guided procedure with the seed on
paper and a read-back check. An automatically created wallet whose seed nobody
wrote down would not be convenience, it would be a trap.

### Step 5 needs two things, not one

For wallet software on your home network to actually reach the node, **both**
must be right:

1. the release in the wizard (or later under *External wallets*), and
2. `RPC_BIND=0.0.0.0` in your `.env`.

The port alone is useless as long as `rpcallowip` does not let it through — and
the other way round. Both together is deliberate: an open RPC interface is not
something that should come about with a single click.

What the details on that page are: a separate access for wallet software,
not the application's own. It can send exactly the RPC calls Sparrow sends —
query the chain, submit transactions, and keep the watch-only wallet Sparrow
creates inside the node, which holds no private keys. It cannot stop or
reconfigure the node. Nobody can move money with it, because there are no
private keys in the node.

Up to 1.6.1 Sparrow was given the application's own credentials, which allow
every call. The first start after the update replaces them; Sparrow then
needs the new details from that page once.

## What the wizard writes

| File in the `config` volume | Contents |
|---|---|
| `bitcoind.conf` | from `app/templates/bitcoin.conf.tmpl`, with generated `rpcauth`, performance and network values |
| `tor.conf` | from `torrc.tmpl`, with the onion services your visibility choice calls for |
| `lnd.conf` | alias, colour, announced addresses, fees |
| `pool.conf` | only when you switch mining on: where bitcoind's socket is, the address for the reward, the pool's name and its keys |
| `<name>.ready` | the release — only with it does a service start |

The application generates its RPC password itself and puts only the hash into
the configuration. It is never shown, and you never have to enter it anywhere.

Wallet software gets a second user of its own, limited to the calls Sparrow
sends (see above). Its password is shown in exactly one place: under
**External wallets → Wallet software**, when you allow your own machine to
use the node. Without that release it is shown nowhere.

The mining service has no RPC login. It talks to Bitcoin Core through a socket
in the data folder (see *Solo mining on your own node*).

## The container network

The five containers live in their own network with **fixed addresses**:

| Service | Address (default) |
|---|---|
| app | `10.83.33.10` |
| bitcoind | `10.83.33.11` |
| lnd | `10.83.33.12` |
| tor | `10.83.33.13` |
| pool | `10.83.33.14` |

**Why fixed.** Tor runs in its own container and forwards connections arriving
at your .onion addresses to bitcoind and LND. For that it needs a target that
is correct — always:

- Without a target Tor uses `127.0.0.1`, meaning its own container. Neither
  bitcoind nor LND listens there — the .onion addresses would be out on the
  network with nobody arriving at them.
- A name like `lnd` will not do: Tor resolves it only at startup. If LND gets a
  different address afterwards — after an update, after a restart of the
  machine in a different order — the service points into the void.

**Tor holds the onion services itself**, in its own configuration. The obvious
alternative — letting bitcoind and LND create them through Tor's control port —
loses LND's services on every restart of Tor. Here Tor creates them on every
start by itself, and **there is no control port at all**. The keys live under
`DATA_FAST/tor/onion-bitcoind`, `onion-lnd` and `onion-wachturm` — as long as
those stay, your addresses stay.

**If the network collides.** `docker compose up` then aborts with *"Pool
overlaps with other one on this address space"*. Set `NETWORK_PREFIX` in the
`.env` to a different free private /24 (for example `10.84.33`) and start
again. The application switches rpcallowip and Tor over by itself.

## Resource limits

The `.env` holds **hard upper bounds** for CPU and memory per service. Within
those bounds the application regulates itself: during the initial setup the
database cache may be large, afterwards it winds it back down.

Three presets sit as comments in `example.env`: **frugal**, **balanced**
(default) and **full power**. The reasoning: on a NAS there are usually other
services running, and they should not stall just because the chain is being
verified here.

## Storage split

Two mount points are enough, the application creates the substructure:

| | What | Size |
|---|---|---|
| `DATA_BULK` | blocks and core indexes | ~840 GB |
| `DATA_FAST` | chainstate, `blocks/index`, SQLite, LND, Tor, the mining service | ~25 GB |

Bitcoin Core's data directory is split three ways for this. One detail makes it
possible: `blocks/index/` stays in the data directory even with `-blocksdir` —
a small random-access database that belongs exactly there.

## The images

All built ourselves, no third-party images, no `:latest` tags:

- **bitcoind** — official release from bitcoincore.org. The build imports the
  builder keys from a pinned `guix.sigs` commit and requires **at least three
  valid signatures**. Otherwise it aborts.
- **lnd** — GitHub release, `manifest-*.sig` against the pinned Lightning Labs
  key.
- **tor** — Debian package, verified by apt against the Debian archive key.
- **pool** — `pool_sv2` from the Stratum V2 project (sv2-apps). It is built
  from a pinned commit: git checks that content and commit hash match, and the
  Rust packages come from `Cargo.lock` with their checksums. The licences of
  the project and of every package inside ship in the image, under
  `/usr/share/licenses/sv2-apps/`, together with our own correction
  (`images/pool/patches`) and its reason.

### Building yourself instead of pulling

Normally the compose pulls the finished images from the GitHub registry. Every
service also has a `build:` section, though — so you can build directly on the
machine without waiting for a build in the cloud:

```sh
docker compose build app
docker compose up -d app
```

For the web interface this is particularly worthwhile: the `app` image is two
Python-slim stages without Rust and without Node, it is done in a few minutes,
and most of that is downloads. `bitcoind`, `lnd` and `tor` build just as well
but take longer — they verify signatures along the way.

What you need is the project folder on the machine (`git pull`) and Docker with
buildx. Afterwards the sidebar footer shows the new version.

## What an update costs — and what it does not

The most common worry when running real channels: does the node have to go
offline for this all the time? No. It depends on WHAT is being updated.

| What is updated | What restarts | What that means for your channels |
|---|---|---|
| **SatoshiCortex** (`SATCORTEX_VERSION`) | only `app` | **Nothing.** LND and bitcoind keep running, channels stay online, forwards keep going. The web interface is away for a few seconds. |
| **Bitcoin Core** (`BITCOIN_VERSION`) | `bitcoind` | LND briefly loses its chain source and reconnects. Channels stay open. The stop gets a 10-minute grace period so Core closes its database cleanly. |
| **Mining service** (`MINING_VERSION`) | only `pool` | **Nothing.** A miner reconnects by itself. |
| **LND** (`LND_VERSION`) | `lnd` | The only case with a real outage: during the restart your node is offline for its peers and forwards nothing. One to two minutes is usual, longer with a database migration. |

This follows from the compose: `app` depends on no other service. A
`docker compose pull && docker compose up -d` swaps only what has a changed
image.

**Before an LND update**, once capital is in channels:

1. Verify the channel backup (interface: *Lightning → Setup*), so that a
   corrupted file is not the only one you have.
2. Change the version line in the `.env`, then `docker compose up -d lnd`.
3. After the start, check that the channels are **active** again and the
   watchtower counter keeps running.

**What a restart does NOT require:** any arrangement with your peers. A channel
survives outages — that is part of the design. Only longer absence costs
reputation: Lightning nodes prefer peers that are reachable.

### Following `latest` — or a fixed number

`SATCORTEX_VERSION=latest` is the default in `example.env`, and it is the
comfortable way: updating the app is then `docker compose pull && docker
compose up -d`, and your `.env` never changes.

The update box under *Settings* knows which of the two you follow and says the
matching thing: with `latest` it tells you to pull again and **never** hands you
a line with a number in it — copying one would pin you to that version, and
from then on no update would ever arrive. With a fixed number it shows the line
to raise, and mentions that `latest` would spare you that in future.

It learns this from the compose file (`SATCORTEX_ABBILD_TAG`, since 2026-09-23).
A compose file from before that does not pass it on; the box then names both
ways instead of guessing. Take over the current `docker-compose.yml` to get the
exact advice.

The box also shows **when** it last looked. It checks for a new SatoshiCortex
version every six hours, for Bitcoin Core and LND once a day.

## Applying a new version of Bitcoin Core, LND or Tor

The third-party versions live in your `.env`, **once** each:

```
BITCOIN_VERSION=31.1
LND_VERSION=v0.21.8-beta
TOR_VERSION=latest
```

The compose takes them from there — for the image name and for the build
argument. There are no two numbers that can drift apart.

**Applying an update is therefore:**

```
docker compose pull && docker compose up -d
```

Nothing more. No building, no repository, no detour.

### Where the image comes from, without you doing anything

The images are BUILT from the official release — the Dockerfile verifies the
signatures against pinned publisher keys along the way (for LND at least three
must check out). They therefore exist only in versions that have passed through
CI once.

So that you do not have to wait for that, the pipeline **checks daily by
itself**: if Bitcoin Core or LND has a new release that is not yet in the
registry, it is built and stored. Nobody has to touch the project for it — no
proposal, no merge, no new version.

Tor has no fixed number here (the image takes the current Debian package); it
is therefore rebuilt weekly so that `latest` carries the security updates.

The **highest** version is taken, not the most recently published one. Bitcoin
Core maintains several branches in parallel: on 2026-09-02 `v29.4` (10 July)
came before `v31.1` (8 July) in the list sorted by date. Taking the first entry
would "update" from 31.1 to 29.4.

### When it is applied is your decision

An image being ready does not mean it is running. What runs is what is in YOUR
`.env`. The web interface shows under **Settings → Updates** what is new (the
query goes over Tor, so it does not reveal that a node is standing here).

It names a new version only once its image is in the registry — it asks the
registry over the same Tor route. A release is often tagged before its signed
files are out, and our image follows only after that; until then the page says
the version has been released and its image is still being built, and shows no
line to copy. If the registry cannot be reached, the version is named anyway,
with a note on what a `manifest unknown` would mean. For LND the running
version is read from LND itself; before LND has started for the first time,
the shipped version is compared, and the page says so.

### When a pull comes up empty

`manifest unknown` means: this version has not been built yet — for instance
because the release is only a few hours old. Two options:

* Wait. The next check is the following morning, and you can also trigger it
  immediately in the Actions interface under **"Build images" → "Run
  workflow"**, for exactly one image and exactly one version.
* Put the number in the `.env` back. Then everything carries on as before.

*(Building yourself would work too — `docker compose build lnd` — but for that
the Dockerfiles have to sit next to the compose. If only `docker-compose.yml`
and `.env` are there, it fails with `lstat .../images: no such file or
directory`. For normal operation you do not need this.)*

**What to keep in mind.** With LND a database migration is **irreversible** —
LND explicitly refuses to go back to an older version. As long as no wallet
exists, that is moot. Once capital is in channels, a backup belongs beforehand.

An older Bitcoin Core version, by the way, does not fall out of the network:
the consensus rules are backwards compatible.

## Running Lightning

Up to here it was about the node. This section is about operating it: getting
money in, opening and closing channels, staying reachable. It assumes the chain
is there and the wallet has been created — before that LND permits none of it,
and that is LND's condition, not ours.

### Five tabs, five responsibilities

| Tab | For what |
|---|---|
| **Wallet** | The MONEY. On-chain balance, channel balance, transactions, depositing, sending, receiving, paying. |
| **Channels** | The CONNECTIONS. An overview, one row per channel, earnings, fees and rebalancing, opening and closing, what went through your node, watchtowers. |
| **My network** | The NEIGHBOURHOOD. Your peers and the best candidates for a new channel as a picture, and below it the full list of suggestions. |
| **Node** | The IDENTITY. Pubkey, alias, announced addresses, reachability, your node in the network, proof of ownership. |
| **Setup** | Everything you do ONCE. Create or restore a wallet, backup, unlock method, delete the wallet. |

The split is deliberate: setup used to live under *Wallet*, and what you went
looking for there — the contents — was not to be found.

### Two locks, and they protect different things

These get confused constantly, so once, properly separated:

| | Wallet password | Transaction PIN |
|---|---|---|
| **Whose is it** | LND's | SatoshiCortex's |
| **What it does** | Decrypts the wallet at startup | Releases individual operations |
| **When asked** | After every restart of LND | Before every operation that moves money |
| **Without it** | The node runs, but the wallet stays closed | Everything readable, nothing movable |

**The wallet password** you choose when creating the wallet. It encrypts LND's
key store on disk — without this password LND does start, but the wallet stays
locked: no channels, no payments, no balance.

It is **not** the same as the twenty-four words. The words restore the wallet
on a new machine; the password opens it on this one. Whoever loses the password
but has the words gets to their money. Whoever loses the words is not helped by
the password either.

**The PIN** is our own barrier and has nothing to do with LND. Five to twelve
digits, set up under *Settings*. It stands in front of exactly six operations —
and only those:

1. Sending on-chain
2. Opening a channel
3. Closing a channel
4. Paying an invoice
5. Rebalancing
6. Deleting the wallet

Anything that merely looks is **not** behind it: a fee estimate, viewing an
invoice, querying the graph, reading the balance. A lock in front of a query
that does nothing makes the lock annoying and nothing safer.

Issuing or revoking a key for an external wallet sits behind it too, and
settings do not: fees, watchtowers, the backup target and locking the wallet
work as before. *Lock wallet* is the emergency brake — it must work at once.

**No PIN set up?** Then the same field asks for your **account password**
(since 2026-11-15). Until then no PIN meant no second check at all: whoever
found your browser open could send without further ado. The PIN is simply the
quicker of the two.

Wrong tries count **per session**. Five lock that one session for fifteen
minutes; a stolen session that guesses only locks itself, never you.

### How the wallet opens again after a restart

Three ways, and the choice is yours. It lives under *Lightning → Setup*:

| Way | What happens | What it costs |
|---|---|---|
| **off** | Nothing is remembered. After **every** restart you type the wallet password. | The node stands still until you are there — including at three in the morning |
| **remember** | Nothing goes to disk. The application keeps the password **as long as it runs**. If it restarts LND, it opens the wallet itself. | After a power cut you type again |
| **file** | The wallet password in plain text next to the wallet. The node carries on by itself after a power cut. | **Whoever has the disk has both** |

For a routing node that should stay reachable, **remember** is usually the
sensible middle ground: application updates and planned restarts pass through,
a real power cut asks for your hand once.

A fourth way — a vault with its own password — stood here until 2026-09-10 and
has been dropped. It only traded one secret for another without gaining
anything.

### Getting money in

Two ways, and they are different:

The wallet page keeps both apart. The balance on top comes in two blocks —
*On-chain* and *Lightning · in your channels* — each with the two buttons that
belong to it, and those jump to the matching panel further down. Directly
under the balance stand your transactions; below them the panels sit in two
sections, *On-chain* (`bc1…`) and *Lightning* (`lnbc…`).

**Depositing on-chain.** Under *Wallet → Deposit* the node generates an address
together with a QR image. The money then sits in the node's on-chain wallet and
is the basis for channels. It needs confirmations: only what is confirmed can
be spent.

**Receiving over Lightning.** Under *Wallet → Create a Lightning invoice* you issue an invoice:
amount, purpose, validity. Out comes a BOLT11 invoice with a QR image that you
pass on. Below it are the most recently issued invoices with their state —
open, paid, cancelled.

**You do not have to reload anything.** Since 1.2.0 the panel waits on that one
invoice: your node reports by itself the moment it is paid, and the line under
the QR code says so. Leave the window open and hold out the code; you will see
the payment arrive. If nothing happens, nothing happens — no error, no blinking.

**Withdrawing an invoice.** *Withdraw* next to a still-open invoice makes it
unpayable. Worth knowing, because an invoice otherwise stays payable until it
expires — including by someone who still has the QR code on screen. It moves no
money and needs no PIN. It only works while the invoice is open: one that is
already holding a payer's money is left alone.

**What this requires and what is often overlooked:** an invoice can only be paid
if there is enough balance on the FAR SIDE of your channels. A freshly opened
channel has everything on your side — you can pay, but not receive. The
interface says so, instead of issuing an invoice nobody can pay.

You get inbound liquidity when someone opens a channel TO you, when you pay
through your channels (that moves balance to the other side), or through swap
groups such as LightningNetwork+.

### Channels

**The page.** On top an overview, like the balance in the wallet: capacity,
what is on your side and on the far side, and what the last 30 days earned
net — with buttons that jump to opening, rebalancing, fees and earnings. Below
it one row per channel: the bar, the capacity, the fee with its automation
step, the maximum per payment, how reachable the peer was, and the net of the
last 30 days. A row unfolds into everything about that channel — its balance,
its age (from the block in its channel id, not from LND's uptime counter), who
opened it, the steering of fee and maximum, what it has earned and cost since
opening — and the buttons that act on exactly this channel. *Rebalance from
here* and *Close channel* do not act on their own: they pick this channel in
the checked dialog further down and jump there, PIN included.

Below the list the page is split into sections with a heading each:
*Earnings*, *Steer* (fees, rebalancing), *Open & close*, *Watch* (what went
through your node, route knowledge) and *Protection* (watchtowers). On a phone
every row and every table turns into stacked blocks with the column names
beside the values — nothing scrolls sideways.

**Rebalancing.** A payment to yourself: out through one channel, back in via
another peer. The search runs on the server for up to five minutes, so you can
leave the page and come back to it. *Maximum fee* is what the round trip may
cost at most; left empty, that is 1 % of the amount and at least 5 sat.
Attempts that fail cost nothing. Tick *Also try smaller amounts* if half the
amount, or a quarter, is worth having when the whole does not get through. The
app still moves money once at most, and the maximum fee shrinks in proportion.
Without the tick it stays with the amount you entered.

While the search runs, and when it fails, the app says how many routes were
tried and where they got stuck: right after the peer you leave through, along
the way, or just before the peer you come back through. If the outcome is ever
open, nothing is sent a second time; the app follows that payment until it is
settled.

**Look first.** Under *Channels* you can inspect a peer before opening a
channel to it. The information comes from your OWN graph — every node announces
itself, and yours heard it. Nobody is asked and nobody is told whom you are
considering a channel with.

Three findings stand separately instead of being averaged into a grade: how
long the peer has been silent, how thinly it is connected, and whether it
announces an address at all. Whoever wants to accept one of them should know
which.

Below them stands what the daily measurement knows about the node: whether it
looks like a sink or a source, what others charge to reach it against what it
charges itself, and how many nodes it would bring newly within your reach —
see *Suggestions for new channels* below.

**Opening.** Amount, peer, speed. Beforehand the interface works out what the
on-chain fee costs and what stays free afterwards — including the reserve LND
holds back for a force close. A channel below roughly one million satoshis
forwards practically nothing; that is there as a warning, not as a bar.

Publicly announced channels are the default. A private channel appears in no
graph — then nobody can route through you.

**Closing.** Amicably it takes one confirmation, in dispute the agreed lock
period. Both are stated.

**Fees.** Settable per channel: base fee and rate in ppm. Steering during
operation is simple: make it expensive where a channel is draining, cheap where
it should be refilled — by hand, or by the automation below. A channel you
pick by name in the fee panel and set by hand is marked *fixed*; the automation
leaves it alone from then on. Setting *all channels* by hand marks nothing — on
automatic channels the automation sets its own rate again at its next turn.

**Maximum per payment.** Every channel announces the largest single payment it
forwards (`max_htlc`). Too large, and senders try amounts that fail on the
balance anyway; too small, and the channel forwards nothing worth having. Set
it in the unfolded row — *fixed* to an amount, or *following the fill level*:
half of what is spendable on your side, rounded down to 10,000 sat, never below
1 % of the capacity, and only re-announced when it is off by more than a
quarter. The application checks it against what LND accepts for that channel
(the in-flight limit negotiated when it opened) and says so before it tries.

### What the network charges — and the automatic mode

The obvious thing would be to put a number in the fee field — *"the network
median is around 143 ppm"* — looked up once and then written down. Such a
number ages silently: you cannot tell by looking at it when it was last
correct.

**Your node knows the answer itself.** It holds the network map in memory
anyway: every public edge with both directional policies, and each policy says
what its operator charges for forwarding. Once a day the application reads that
out and files the result. No foreign source, no explorer, no service — the same
line as everywhere else here.

The panel then shows:

- **Median** — the honest middle. Not the average: there are policies with
  fantasy prices in the millions that nobody ever routes through, and they drag
  any average into the absurd.
- **The middle of the network** (lower to upper quartile) — the range the large
  majority actually sits in.
- **What you charge yourself** — read from the graph, so the way the network
  sees you. Not from a note of ours.
- **The four-week band**, once enough measurement days exist.

**The band moves along.** It is the minimum and maximum of the daily medians
from the last four weeks, and every new measurement day pushes the oldest one
out.

**The automatic mode** prices each channel by how full it is on your side. The
anchor is today's network median, bounded by that band — or, once there is
enough of it, what others charge to reach that channel's peer (see *The
anchor per peer* below). Each channel gets a step of it:

| On your side (average) | Step | Rate |
|---|---|---|
| 80 % and more | 1 | half the anchor |
| 50 – 80 % | 2 | the anchor |
| 20 – 50 % | 3 | one and a half times the anchor |
| below 20 % | 4 | three times the anchor |

Plenty on your side may flow out cheaply; where it runs dry it gets dearer, so
the channel does not empty completely. With *following the fill level* the
maximum per payment moves along with it.

**The anchor per peer.** The network median is the middle of all routes. A
peer that many payments head for is worth more than that: whoever forwards to
it for the network median while everyone else charges three times as much
gives the difference away — and their channel is the first to run dry. So the
daily measurement also notes, for each of your peers, the median of what the
*other* nodes charge to reach it; your own channel to it does not count.
Once at least three of the last seven measurement days rest on five or more
such channels, the median of those days becomes that channel's anchor. It
stays between half and five times the network anchor, so a peer with a few
odd neighbours cannot push your rate to the absurd. Until then the network
median applies. Each row says which anchor it uses.

**A discount on the way back.** In step 4 — nearly empty on your side — the
automation also makes the opposite direction cheaper: a negative inbound fee
of half the anchor on exactly that channel (LND 0.18 and later; an older node
gets everything else, without the discount). Payments that come in over it pay
that much less in total, so routes through it get picked more often — and
every one of them refills it. LND never charges less than zero for a forward.
In every other step the discount is taken off again. When a channel leaves the
automation — set to *fixed*, set by hand, or the switch turned off — the
discount it set goes with it; should LND not answer at that moment, the next
run takes it off. The automation only ever touches an inbound fee that is
empty or its own. One set outside the application — a rate or a base fee —
stays exactly as it is, and that channel gets no discount from the automation.

**Your own discount on the way back.** In a channel's row, *Return-route
discount* has a choice of its own: *automatic by fill level* — the step-4
discount above — or *fixed*, with the discount in ppm. You enter it as a plain
number; LND stores it as a negative inbound fee. A fixed discount is set at
once, even without a network measurement, and it replaces one set outside the
application; the inbound base fee goes to 0 with it. From then on the
automation leaves it alone — in every step, and when the switch is turned off.
A fixed 0 means no discount at all, and the automation stays out of it too.
Back on *automatic*, the automation takes the fixed discount over as its own:
it keeps or changes it in step 4 and takes it off in the other steps and on a
channel whose fee is fixed. A discount changed outside the application in the
meantime is no longer the one you fixed, and it stays as it is. Should LND turn
a fixed discount down, nothing changes — neither your choice nor what the
automation had set. A node older than LND 0.18 knows no inbound fees; there the
application says so instead of asking LND. The row shows what applies now:
the discount, a surcharge if one was set outside the application, and an
inbound base fee if there is one.

**It decides on the average, never on the moment.** The fill level of every
channel is measured hourly and kept for two weeks. The automation looks at the
average of the last 24 hours — or 72, if you choose *every three days* — and
touches a channel at most once in that period. A burst that empties a channel
for ten minutes and flows back right after changes nothing. A channel without
enough measurements — right after the update, or a channel that is new — waits
until at least half the period has been measured; until then its row says it
is still measuring. At the step boundaries there are five percentage points of
slack, so a channel sitting at 50 % does not flip back and forth.

**Several channels to the same peer cost the same.** Whoever routes through
your node sees parallel channels to one neighbour as a single way and reckons
with the dearest of them; which one the payment then takes is up to your node.
So the step of all automatic channels to one peer follows the fullest of them,
and they change together. The maximum per payment stays that of each channel.
A channel set to *fixed* is left alone and sets no example.

**It never moves money.** It changes the price and the maximum per payment,
nothing else. Rebalancing stays a button you press, with your PIN.

**One switch for all, one choice per channel.** The switch in the fee panel
puts every channel on automatic that you have not decided on yourself. In a
channel's row you can choose *automatic* or *fixed* for that one channel —
automatic channels are steered even with the switch off, fixed ones never. Five
things matter here:

1. **Today does not count towards its own band.** Otherwise today's measurement
   would always lie within its own bounds: an outlier would open its own limit
   and strike through unchecked. Guarding against exactly that is the point of
   the band.
2. **It touches nothing before a band exists.** Below seven measurement days
   nothing happens — a band made of two points is not a safeguard, it is a
   costume.
3. **It only touches the rate, the inbound discount and the maximum per
   payment, never the base fee** — and never a channel on *fixed*, nor a
   discount on the way back that you fixed.
4. **It leaves trivia alone.** Every change is an announcement to the whole
   network; whoever broadcasts daily over two ppm falls foul of the peers' rate
   limiting and in the end reaches fewer of them than someone who keeps still.
   Below five ppm difference the rate stays put.
5. **It writes down what it did.** Every change goes into the log with the
   channel, its step and the average fill level it was based on.

What the automatic mode *would* do is shown even when it is **off** — in the
fee panel and in every channel's row. A switch with a surprise behind it does
not belong on a node holding money. And turning it off leaves the rate where it
is — nothing springs back.

**"Adopt median"** only writes the number into the field. It is applied with
*Set fees*. That is deliberate too.

**Without channels nothing happens**, and the interface says so: there is then
simply no channel policy to set anything on.

**Measurement only starts once the network map is there.** A freshly started
node knows a few hundred channels instead of thirty thousand; a median from
that would be a number without backing — and it would then sit in the band for
four weeks. Until then the panel says it is still waiting.

### Earnings per channel

What a channel brought in, against what it cost — per 7, 30 or 90 days or since
the start. All of it comes from your own LND:

- **Earned** is the fee of every forward, counted at the **outgoing** channel.
  That is where you sold liquidity; the incoming side only delivered the
  payment.
- **Opening** counts only if you opened the channel — the fee of the funding
  transaction, found by the label LND writes on it.
- **Rebalancing** counts at the channel that was **refilled**: that is the one
  the money was spent for.
- **Closing** is the fee of the closing transaction, again by its label.

On top the totals for the period and a chart per month, earned against costs.
Below it one row per channel, with what a million sat of its capacity brings in
a month — the number that compares a small channel with a large one. Closed
channels keep their final balance in a section of their own.

Two limits. Fees of outside swap services such as Boltz never reach LND and
are not in it — the page says so. And forwards are only as old as LND's own
history: what happened before a restore from the twenty-four words is gone.

### Missed forwards

Forwards that failed on **your** side: someone was ready to pay, and your
channel could not carry it. Counted at the channel the payment was meant to
leave through, per 7, 30 or 60 days — the HTLC stream is kept for 60 days.
Three reasons count:

- **too little on your side** (`INSUFFICIENT_BALANCE`),
- **above your maximum per payment** (`HTLC_EXCEEDS_MAX`),
- **channel not usable at the time** (`LINK_NOT_ELIGIBLE`).

Next to the attempts stands the amount that did not get through and the fee
that was on offer for it. A channel that shows up here a lot is too empty on
your side, or too small.

Probes are included. Other nodes test with payments that cannot be settled
whether a route holds, and they fail on an empty channel just the same. LND
does not say how much of it was real money, so the numbers show where there
is demand — not what you surely missed.

### Suggestions for new channels

Which peers bring flow, rather than just draining your side? Once a day,
while it reads the network map for the fee median anyway, the application
notes a few numbers for every node — in the same pass, without reading the
graph a second time:

- **Newly reachable** — how many of its neighbours you cannot reach in two
  hops today.
- **Sink or source** — an estimate from fees. A *sink* is a node others
  charge a lot to reach, while it charges little itself: money flows out
  towards it, and a channel to it earns as long as there is something on your
  side. A *source* is the opposite: money comes in from it, and a channel to
  it refills your side. Below five channels in either direction, or without a
  clear gap (twice as much and at least 100 ppm apart), it says *balanced* or
  *unclear*.
- **Size** — number of channels and their total capacity.
- **Smallest channel** — the smallest channel the node has today. It is a
  hint at the size it accepts, not a promise: no node announces its minimum,
  it may have opened that small channel itself, and it may have raised its
  limit since. If every channel is in the millions, a 100,000 sat channel
  is unlikely to be accepted. It appears after the next daily measurement
  (or *Measure now* under *Fees*) in the list, in the card of *My network*
  and under *Look at the node*.

The list sits in the *My network* tab, below the picture. It shows only
nodes with at least 10 channels, a median of one million sat or more per
channel, and at least 90 days of age; your own peers are left out. One switch
sorts the picture and the list together: by new routes, sinks, sources or
size. The first twelve carry an orange rank number — those are the ones in the
picture. Name and address type (clearnet or Tor only) come from your own graph
as well. *Open a channel …* switches to *Channels*, puts the pubkey into the
field for opening and looks the node up there — nothing is opened until you
confirm it yourself.

In German the interface calls the two roles *Empfänger* (receiver) and
*Zahler* (payer): a button reading *Senken* looked like the verb.

All of it is your own node's view of the network. No ranking from outside,
and nobody learns which nodes you looked at.

### My network

The same numbers as a picture, in a tab of its own on the left under
*Lightning*. Your node sits in the middle, your peers on the inner ring — one
point per peer, even with several channels — and the twelve best suggestions
on the outer ring, in the order the switch above the picture picks.

- **The ring around a peer** shows where the balance sits: the orange part is
  your side, the rest is theirs. The line from your node to it grows with the
  channel; a dotted line means the peer is not connected right now.
- **The arcs** run from a suggestion to the peers it already has a channel
  with, bending towards the middle, so you see at a glance whether a new
  channel would open new routes or run parallel to one you have.
- **The colour of a suggestion** is its role: orange for a sink, blue for a
  source, beige for balanced. The size of a point follows the node's size in
  the network.

Tap a point and it comes forward together with everything it is connected
to; the rest fades. The card beside the picture — below it on a phone —
gives its figures. For a peer: your channels with it, both sides of the
balance, the forwards out to it and the fees they earned in the last 30 days,
and the forwards that failed on your side. For a suggestion: what it brings
newly within reach, its size, its fees, which of your peers it is connected
to, and *Open a channel …* as in the list. Tap an empty spot or press Escape,
and the card goes back to your own node: peers, channels, both sides in total.

It is your node's neighbourhood, not the whole network. The whole graph has
around 17,000 nodes; drawn, it would be a tangle that does not tell you whom
to connect to.

### One node address, three things you can do with it

Under *Channels* there is ONE field for the peer and three buttons below it:

- **Look at the node** — queries only your own graph. Nobody learns that you
  looked. You get: how long it has been silent, how thinly it is connected,
  whether it announces an address at all.
- **Connect** — establishes a bare connection. No channel, no satoshi. Useful
  to see in advance whether a node is reachable. The connection is NOT
  permanent: if it drops, LND will not rebuild it without a channel. Over Tor
  this can take up to half a minute. If no connection comes about, the message
  says so — your Lightning is still running, and a second try often works.
- **Open channel** — connects by itself. You do not need the middle button for
  it.

**When the peer says no.** Whether a node accepts your channel, you only learn
by asking. If it refuses, the message says so — *the peer refused the
channel* — with its reason: too small (with its minimum in sat, when it sends
one, as LND does), too large, too many new channels waiting on its side, its
operator's own rules, or an error on its side such as not being in sync yet.
Any other reason is shown in the peer's own words. Nothing was sent in that
case and your balance is unchanged: Lightning moves the funds only after the
peer has agreed.

**The pubkey alone is enough everywhere.** 66 characters, exactly as they
appear in any explorer. The address behind it (`@host:9735`) you may send
along, but you do not have to — if it is missing, your node fetches it from its
own graph.

You should send it along in exactly one case: when the peer is not in the graph
at all yet, because it has no public channel. Then nobody knows it, and the
address has to come by hand. That is the same case in which others cannot find
YOU — see below.

### Who may open a channel to you

You confirm nothing. **Anyone can open a channel to you** without asking — as
long as they meet your rule. And that is a single number: `minchansize` in the
`lnd.conf`. LND's own description (`sample-lnd.conf`, v0.21.3-beta):

> "The smallest channel size (in satoshis) that we should accept. Incoming
> channels smaller than this will be rejected."

Anything below that your node rejects silently and automatically. You see
nothing of it — no notice, no log entry in the interface.

**That is not cause for concern, it is the normal case.** Whoever opens a
channel to you commits THEIR money, not yours. You get inbound liquidity for
free, and that is exactly the scarce part. What it does cost you: every extra
channel raises the on-chain reserve LND keeps for a force close — negligible
with one channel, not with twenty.

**Settable** under *Node → Lightning*, next to name and colour.
Default 100,000 sat, range 20,000 to 16,777,215. All three values land in the
same file, so a change costs ONE restart of LND — and afterwards the wallet is
closed if you have not set up auto-unlock.

**The trap the setting exists for:** if you take part in a liquidity ring, set
`minchansize` BELOW the ring size. If it sits exactly on it, the channel you
earned fails over a single satoshi of difference — and it looks as though the
peer did not deliver. Found on 2026-09-18 on a real ring of 100,000 sat, with a
lower bound of exactly 100,000.

### Your name on the network — and why directories do not show it

A finding from 2026-09-18, and it is **not a bug in this software**.

Whoever enters an alias under *Node → Lightning* will still not find it at
Amboss or LightningNetwork+ afterwards — the public key is shown there instead.
The reason is in BOLT 7, the gossip rulebook, in the section on
`node_announcement`:

> if `node_id` is NOT previously known from a `channel_announcement` message
> [...] SHOULD ignore the message.

A node WITHOUT an announced channel is not a known node on the network. Its
name announcement is neither accepted nor relayed — regardless of what its
configuration says. Directories therefore cannot know the name at all and fall
back to the key.

**This is how you check that everything is right on your side:** under
*Lightning → Channels*, panel **"Your node on the network"**, line *Name*. What
stands there comes from LND's own `getinfo` — from the node itself, not from
our settings file. If the name is correct there, everything is set correctly;
all that is missing is the first public channel. With it the name appears
everywhere within minutes.

Measured exactly that way on 2026-09-18: LND reported the chosen alias, the
node had zero channels, and LightningNetwork+ showed the key. All three
observations together are precisely what BOLT 7 predicts.

### Staying reachable

Under *Node → Reachability* the application builds a real connection from the
outside — over Tor, to the addresses your node ANNOUNCES. That is the right
question: does somebody who only knows the announcement actually find a way
here? The measurement takes up to half a minute per address.

All routes are measured: your clearnet address, bitcoind's .onion
**and** Lightning's and the watchtower's. If an .onion reports *"refused"*, Tor
found your service but nobody accepted behind it — that has nothing to do with
the router.

On the clearnet: without a forwarded port 9735 you only open outbound channels
and are a dead end in the graph. Without an announced address likewise — even
with the port open. Over Tor no forward is needed.

### Watchtowers

Two directions, both switched on:

- **You watch other people's channels.** The most direct contribution there is:
  you prevent fraud against people you will never meet. Your tower address is
  under *Channels* — without it nobody can add your tower. **With Tor**, Tor
  offers it under its own .onion address, separate from the node's, and it is
  reachable without a port forward. **On the clearnet** it needs port 9911 in
  the router.
- **Your own channels are watched.** You add foreign towers there too, and
  remove them again.

**Adding your own tower to yourself protects nothing.** It runs on the same
machine, behind the same power supply, on the same disk — and a watchtower
exists for exactly one case: that THIS node is not running. If it is not
running, your own tower is not running either. The application therefore does
not count it as protection and marks it in the list.

**And foreign towers disappear silently.** Public tower lists age quickly; a
tower whose .onion no longer exists stays in the list as an entry. There is a
**Check** button per row for that: it builds a connection over Tor to
exactly that tower and says whether anyone accepts there. That finally makes
"no session" distinguishable — either the tower does not answer, or there is
simply nothing to back up yet. Add several and check whether one really holds a
session: added is not watched. The risk is small: a tower cannot move money and
does not see your channels. It learns your node pubkey and how often new
channel states arise, nothing else.

What a tower CANNOT say: how many channels it watches. It receives encrypted
packets and can only open them once the matching transaction appears in the
chain. It does not know itself what it is watching — and that is exactly what
makes it trustworthy.

### Proof of ownership

Places like LightningNetwork+ give you a text to sign with your node key. That
proves the node is yours. Under *Node → Proof* the application does it — and
verifies its own signature straight away: the key LND names in doing so must be
your own. It moves no money and reveals no key.

### A wallet on your phone (Zeus)

Under **External wallets** you connect Zeus to this node. Zeus then talks to
LND directly — balances, channels, invoices, payments — depending on what you
allow the device. The same tab holds the release for wallet software such as
Sparrow, which used to sit under *Settings*.

**Two routes, and only these two:**

| Route | What you do | What it costs |
|---|---|---|
| **VPN** | Set up a VPN for your phone on your router (on a FRITZ!Box: *Internet → Permit Access → VPN (WireGuard)*). In the `.env` set `LND_REST_BIND=0.0.0.0` and `LND_REST_LAN_PORT=8080` (any free port), and redeploy with the current compose file. | Nothing is opened to the internet. Fast. Works only while the phone's VPN is on. |
| **Tor** | Nothing beyond switching on Tor in Zeus. | Slower. In Zeus on the iPhone, Tor is still marked experimental. |

For the first Tor device the node creates an onion address of its own, for
Zeus only. It is announced nowhere, Tor restarts once for it, and it is often
reachable only after a minute or two. When the last Tor device is revoked, the
address goes away too.

**Never forward LND's REST port in your router.** That would put LND's
interface on the internet — which is exactly what the two routes avoid.

**Every device gets its own key**, on its own root key in LND. Revoking a
device deletes that root key: the device's key is worthless at once, and every
other key — including the application's own — keeps working. The key is shown
**once**, as a QR code and as text; the application does not keep it.

**The permission levels**, as checked in LND's permission table (v0.21.3-beta):

| Level | May | May not |
|---|---|---|
| View | see balances, channels, payments, forwards | change anything |
| Receive | also create invoices and deposit addresses | spend anything |
| Pay over Lightning | also pay invoices, set channel fees, connect to peers | send on-chain, open or close channels (both need `onchain:write`) |
| Full | everything, including sending on-chain and opening and closing channels | issue new keys — so a stolen phone cannot mint itself a key that survives its revocation |

**What a key cannot do, and what that means:**

- **There is no spending limit.** LND's macaroons know an expiry, an IP lock
  and custom conditions, but no amount. Whoever holds an unlocked phone with a
  *full* key can spend everything in the wallet and the channels.
- **The PIN of this interface does not apply in Zeus.** Zeus talks to LND
  directly. Turn on Zeus' own PIN or Face ID.
- **A key cannot be tied to one route.** LND's IP lock checks the address of
  the gRPC connection, and LND passes every REST request on to gRPC over
  `127.0.0.1` — for a REST client, the lock would always see the same address.

Creating and revoking keys sit behind the transaction PIN, like every other way
money can leave. They use LND's `admin.macaroon`, and only for that: the
application's own macaroon deliberately lacks the right to issue keys.

In Zeus, leave certificate verification switched off. Your node's certificate
is self-signed; the connection is protected by the VPN or by Tor.

### Hardware wallet apps (BitBoxApp, Trezor Suite)

BitBoxApp and Trezor Suite connect only to an Electrum server. SatoshiCortex
answers the Electrum protocol itself — switch it on under **External
wallets**. There is no electrs and no address index over the whole chain:

1. You **register an account** with its **public** key — the extended public
   key the app shows in the account's details (xpub, ypub or zpub). For a
   plain xpub you also choose the address type, because the key alone does not
   say which addresses the app derives from it.
2. Bitcoin Core follows that account as a **watch-only wallet** and searches
   the chain for its history. It uses the block filters the node builds anyway,
   so this is quick; an optional "in use since" date shortens it further. The
   tab shows the progress. Register several accounts and they are searched
   one after another, never at once; the next one says it is waiting.
3. The app connects and sees balance and history from your own node. Signing
   still happens on the device only — the service merely passes on transactions
   the device has already signed.

**Two routes:**

| Route | What you do | What it costs |
|---|---|---|
| **Home network** | In the `.env` set `ELECTRUM_BIND=0.0.0.0` and `ELECTRUM_LAN_PORT=50001` (any free port), and redeploy with the current compose file. | Fast. Only at home, or over your router's VPN. |
| **Tor** | Nothing beyond switching on Tor in the app. The node creates an onion address of its own while the service is on; give Tor a minute or two. | Slower. |

**TLS or not, on the same port.** Both apps can connect either way; the
service tells them apart by the first byte. Over Tor the connection is
encrypted anyway.

**The port has no sign-in** — the Electrum protocol has none. Whoever reaches
it can ask about addresses and so find out whether one belongs to an account
registered here. Keep it on your home network or Tor. The service limits what
a single connection may ask for (headers per request, size of an answer,
subscriptions, load on Bitcoin Core); a real wallet stays far below those
limits, a flood does not take the application down.

#### Connecting the apps, step by step

Everything the apps need is on the Electrum service card under *External
wallets*: for each route and each app **the finished line to copy** — for
Trezor Suite with `:t` at the end, for the BitBoxApp without — and the
certificate. Below, `NAS` stands for your server's **IP address in the home
network** and `50001` for the port you set as `ELECTRUM_LAN_PORT`. **One port
for both**, with and without TLS — the `50002` in Trezor Suite's example is
only an example.

**Opened SatoshiCortex through a domain name** (a reverse proxy)? Then the
page cannot know your server's address in the home network, and that domain
is no use for Electrum: it points to the internet, and the proxy does not
carry Electrum. The card asks for the address instead — enter the server's
IP address there once; it is kept.

The menu names are the apps' own, in English; checked against Trezor Suite
26.9.2 and the BitBoxApp's source.

**Once, before either app:**

1. **Home network only:** in the `.env`, set `ELECTRUM_BIND=0.0.0.0` and
   `ELECTRUM_LAN_PORT=50001` (any port that is free on the server) and
   redeploy with the current `docker-compose.yml`. For Tor alone, skip this.
2. *External wallets* → switch on the Electrum service. With Tor on, the
   onion address appears after a minute or two; Tor restarts once for it.
3. **Register the account** with its public key and wait until it says
   *ready*. Several accounts are searched one after another. If older history
   turns out to be missing, register the same account again with an earlier
   "in use since" date — the node then searches from there. Where the apps
   show the key:
   - **BitBoxApp:** open the account → *Account information* → *Extended
     public key*. One BitBoxApp account can hold **several** keys — Native
     SegWit and Taproot; switch with *View Taproot* / *View Native Segwit*.
     Register each one you use as an account of its own; a key you leave out
     shows as empty. For a Taproot key starting with `xpub`, choose *Taproot*
     as the type.
   - **Trezor Suite:** open the account → *Details* → *Show public key*; the
     device asks you to confirm. Every Bitcoin account in Trezor Suite has a
     key of its own — register each one you want to see.

**BitBoxApp**

1. *Settings → Advanced settings → Connect your own full node.*
2. **Step 1, endpoint:** the BitBoxApp line from the card, `NAS:50001` — over
   Tor, the .onion line (see below).
3. **Step 2, certificate:** for an encrypted connection, paste the
   certificate from the card. Or press *Download remote certificate* and
   compare it with the card — they must match exactly. Leave the field empty
   to connect without TLS.
4. **Step 3:** *Check*, then *Add*.
5. **Remove the default servers** from the list and restart the BitBoxApp.
   The app itself says why: as long as they stay, your node is only a
   fallback, and the app keeps asking BitBox's servers about your addresses.

**Over Tor:** the BitBoxApp needs a Tor running on the same computer — the
Tor Browser (port `9150`) or a Tor service (`9050`). *Advanced settings →
Enable tor proxy → Set proxy address* `127.0.0.1:9150` (or `9050`), close the
BitBoxApp completely and open it again, then use the .onion address as the
endpoint.

**Trezor Suite (the desktop program)**

Checked against Trezor Suite 26.9.2 for macOS; the German names in brackets.

1. *Settings* (*Einstellungen*) → tab *Networks* (*Netzwerke*).
2. On the **Bitcoin** card, click the small sliders icon — its tooltip reads
   *Custom backend* (*Benutzerdefiniertes Backend*).
3. Under *Backend*, switch *Trezor (default)* to *Custom Electrum server*
   (*Benutzerdefinierter Electrum-Server*).
4. Paste the Trezor Suite line from the card — `NAS:50001:t` without TLS,
   or change the `t` to `s` for TLS — click *Add new* (*Neue hinzufügen*), then
   *Confirm* (*Bestätigen*).
5. **Over Tor:** first *Settings → Application → Tor* (*Einstellungen →
   Anwendung → Tor*) on, wait until Tor is connected, then enter the .onion
   address as `….onion:50001:t` in step 4.

From then on, **every** Bitcoin account in Trezor Suite asks your node — an
account you have not registered shows 0 until you do. Switching back to
*Trezor (default)* undoes it. The browser and phone versions of Trezor Suite
cannot use a server of your own.

**If the app does not connect:**

- **The card says the home network route is closed:** `ELECTRUM_BIND` or
  `ELECTRUM_LAN_PORT` is missing in the `.env`, or the project was not
  redeployed with the new `docker-compose.yml`.
- **The web interface itself no longer starts after the redeploy:** the port
  is taken on the server. Pick another one for `ELECTRUM_LAN_PORT`, redeploy,
  and enter that number in the app.
- **It connects but shows 0:** the account is still searching, or it is not
  registered — in the BitBoxApp, check that every key of the account is.
- **Trezor Suite says *Invalid URL* (*Ungültige URL*):** it takes exactly
  `host:port:t` or `host:port:s` — no `http://`, nothing missing at the end,
  and no space before or after, which easily comes along when copying.
- **Trezor Suite refuses `:s`:** use `:t`. At home the difference is small,
  and over Tor the connection is encrypted anyway.

**Never paste a private key** (xprv, zprv …) and never your seed words. A
private key is refused before it goes anywhere — treat it as exposed if a copy
of it is lying around.

**What this service cannot do, and what that means:**

- **It knows only registered accounts.** Any other account shows as empty in
  the app until you register it.
- **Whoever reaches it sees the history of the registered accounts.** That is
  why it exists only on your home network and over Tor. **Never forward its
  port in your router.**
- **The public key stays in the node.** It is not written to the
  application's settings, which are readable by the group. Removing an account
  unloads its watch-only wallet; registering the same key again brings it back
  with its history.
- **Protocol 1.4 only** — the version both apps and electrs speak. A daily
  check (`tools/electrum_waechter.py`) reads both apps' sources and fails the
  moment either asks for something this service does not answer.

## Solo mining on your own node

A miner on your home network can take its work straight from your node. No
pool in between and no fee: if it finds a block, the whole reward goes to your
own address. The service behind it is the pool of the Stratum V2 project,
[sv2-apps](https://github.com/stratum-mining/sv2-apps), built from a pinned
commit of its source with a correction of our own (see *The images*).

**The miner has to speak Stratum V2.** One that only knows the older V1 gets
no work here. V1 sends everything in the clear: whoever sits in between on your
network can redirect a miner's work to an address of their own. V2 encrypts the
connection, and the miner checks that it is talking to your pool. Look in your
miner's firmware notes for "Stratum V2" or "SV2".

### Switching it on

Open **Mining** in the sidebar.

1. Enter the **address for the reward** and save it. Use one from a wallet
   whose keys you hold, ideally your hardware wallet. Your node checks the
   address. Without one the pool takes no miner, because a block would pay
   nobody.
2. Switch mining on.

- **The first time, bitcoind restarts once.** It opens its mining interface,
  and that line has to go into Bitcoin Core's configuration. Switching off and
  on again later does not restart it.
- **The first work comes by itself** once bitcoind is running again. The same
  goes for every later restart or update of bitcoind.
- **While your node is still catching up with the chain,** a miner gets no
  work. The page says so.
- **bitcoind has to be recent enough.** An older image has no mining
  interface. The page then says so. Redeploy with the current
  `docker-compose.yml`: it fetches the new image even if the version number in
  your `.env` stays the same. `docker compose pull bitcoind` followed by
  `docker compose up -d` does the same. The pool then starts by itself.

A compose file from before 1.9.0 has no mining service; the page then says
so instead of showing the switch. Take the current `docker-compose.yml` and
redeploy. The three lines in `example.env` (`MINING_VERSION`, `MINING_BIND`,
`MINING_PORT`) carry the defaults and need not be in your `.env`.

### Connecting a miner

The page shows the values to enter, each with a copy button:

| Value | What goes there |
|---|---|
| **Server** | your NAS's IP address on the home network, such as `192.168.1.20` |
| **Port** | `3335` (or your `MINING_PORT`) |
| **Pool key** | the public key of your pool, a line starting with `9` |
| **User** | a name for this miner, such as `NerdMiner` |

Some miners want it in one line:
`stratum2+tcp://192.168.1.20:3335/<pool key>`.

**The pool key** is how the miner recognises your pool. It is not secret, and
it stays the same through updates, restarts and a new name. Some firmware calls
it *authority public key*.

**The user** is the name under which the miner shows up on the page. If one
miner's finds should go to another address, put that address in front:
`address.name`. The page then shows that address. If it has a typo, the pool
takes the miner anyway and a find goes to the address from the settings; the
page shows a warning.

**Your NAS's address** is the same one the Electrum card uses, so enter it
once, on either page. Use the IP address: a small miner does not always resolve
names on the home network, and `.local` names not at all.

### Our own miners

Both speak Stratum V2 and were tested with the same pool software that runs
here. Enter server, port and pool key from the page, or paste the one line.
Both ask for a bitcoin address: use the one from the Mining page, without a
name behind it. Before mining, they check that a block would pay that address.

- **[SatoshiNerd](https://github.com/IkarusMK/SatoshiNerd)** is firmware for the
  NerdMiner V2 (LilyGo T-Display S3). The NerdMiner's original firmware only
  speaks Stratum V1. On the page it appears as `nerd`.
- **[SatoshiMiner](https://github.com/IkarusMK/SatoshiMiner)**, from version
  1.6, is a small menu bar app for MacBooks with Apple silicon. It mines while
  nobody uses the Mac and stops as soon as you touch it. To protect the Mac it
  only mines on mains power, with the battery at 80 % or more, and pauses when
  the battery gets warm. You build it yourself with Xcode; there is no
  ready-made download. On the page it appears as `macbook`.

Both are lottery tickets: about 0.4 MH/s for the NerdMiner, about 136 MH/s for a
MacBook with M4 at its gentle level.

### What the page shows

**The pool.** The hash rate over the last ten minutes, and its history over 24
hours, 7 days or 30 days. Point at the chart, or select it and use the arrow
keys, to read a single value. As long as less has been recorded than the chosen
period, the chart shows only what is there and grows with it. The dot at the end
of the 24-hour curve is the current hash rate. Below it: the last hour, the
average over 24 hours, accepted and rejected shares, the best share, and how
many miners are active. The overview shows the most important of this in one
line.

**The Bitcoin network,** as your own node sees it: the difficulty, the next
adjustment, the network's hash rate, the block height, and what the next block
would pay, fees included.

**Your miners,** one line each: hash rate now and over 24 hours, shares,
rejected shares, the difficulty per share, the best share and the last one. A
miner that has been gone for 30 days leaves the list; what it did stays in the
pool's totals.

**Blocks found,** each with its height, the miner, the reward and its state.
A reward can be spent after 100 more blocks. Until then a block can still drop
out of the chain, and the page says so if it does.

**The hash rate is an estimate.** A miner does not report it; the page works it
out from the shares that come in. That is within about a tenth after ten
minutes and much closer over a day. The miner's own display is more exact. The
24-hour average includes breaks: a miner that runs half the day shows half its
hash rate there.

**The odds** are worked out from the current difficulty: the chance per block
and how many years a block takes on average at this hash rate. For a small
miner that is millions to billions of years. It is a lottery ticket, not an
income, and if a share does hit, the whole block is yours.

### The name of your pool

Under *Pool settings*. Up to 32 characters: letters without accents, digits,
spaces and `. _ - + & ! ' ( ) /`. If your miner finds a block, this name is
written into it, for good and visible to everyone, so choose nothing that gives
you away. Left empty, it is "SatoshiCortex". Saving restarts the pool once. The
miners reconnect by themselves, and the counts on the page carry on.

### If a miner finds a block

The pool writes the whole block to `DATA_FAST/bitcoind/solutions` and hands it
to your node, both at once. If bitcoind does not answer at that very moment,
or crashes, the block is on your disk, and the application hands it in again
until your node has taken it. After a crash that can take a little while: your
node may have to fetch the last blocks again first. Until then the page says
"being submitted". It works even if the pool was restarted in between.

### What it can and cannot do

- **Nothing leaves your home network.** No fee, no reports to anyone else's
  server.
- **The port has no sign-in.** Whoever reaches it can mine against your node,
  to an address of their own. That is why it exists only on your home network:
  **never forward it in your router.** Solo mining does not need it.
  `MINING_BIND=127.0.0.1` in the `.env` closes it for the home network as well.
- **The pool talks to Bitcoin Core through a socket** in the data folder, not
  over the network. Whoever holds that socket may ask Core for anything, which
  is more than the mining login up to 1.12.0 allowed. There are no private keys
  in your node to get at. See *SECURITY.md*.
- **Switching off** stops the service. The line in Bitcoin Core's configuration
  stays, so switching on again does not restart bitcoind.
- **The history** is in the application's own database and is kept for 400
  days. The folder `DATA_FAST/pool` from before is no longer used; you can
  delete it.

### Coming from 1.12.0 or earlier

Up to 1.12.0 the service was public-pool, which speaks Stratum V1. After the
update:

1. Redeploy with the current `docker-compose.yml`, or run `docker compose pull`
   first. **bitcoind** has to be updated along with the application and the
   mining service, even if its version number stays the same. It restarts once;
   the mining service's old RPC login is removed.
2. Enter the address for the reward on the Mining page. Until now it was in
   each miner.
3. Put the new values into each miner. It needs firmware that speaks Stratum
   V2.

The history of the old pool is not carried over.

## What needs backing up — and what does not

Three things, three different answers. Confusing them costs money.

**The twenty-four words (seed).** On paper, nowhere else. They restore the
on-chain wallet. SatoshiCortex does not store them — not in a file, not in the
log, not in the state. Whoever does not write them down at creation time has
lost them.

**The channel backup (`channel.backup`).** Off-site, and automatically. The
words do NOT restore the balances IN the channels: that needs the state of each
channel, and it is in this file. It is encrypted with a key derived from the
seed and may therefore go anywhere — someone else's cloud, a USB stick, email.
Without the words it is worth nothing to anybody.

Set up under *Lightning → Wallet*: either download it and file it yourself, or
enter a WebDAV folder into which SatoshiCortex pushes it by itself on every
channel change. For the WebDAV route an **app password** belongs in there, not
an account password: the application has to store it in order to file it
unattended, and an app password can be revoked individually.

**The blockchain.** Not at all. It can be downloaded again at any time — it
costs days, but nothing that could be lost.

### Verifying the backup while the node is still running

That your node can produce an intact backup says nothing about the copy on your
stick. Under *Lightning → Wallet → Check copy* you present the file you
actually hold; LND opens it and names the channels it contains. That proves two
things: it is intact, and it belongs to **this** node — the key comes from the
seed, and another node's backup fails here.

In addition the application compares the number of covered channels with the
open ones. A flawless backup from the day before yesterday does not cover
yesterday's channel — and that is exactly what otherwise only comes to light
afterwards.

The only day on which you can no longer find this out is the day you need it.
So beforehand.

## Restoring a backed-up node

Under *Lightning → Wallet*, next to creating one, stands the second route:
**Restore a backed-up node**. It only works while no wallet exists on this
machine yet.

You need:

1. **The twenty-four words.** From the slip of paper, in this order. Upper and
   lower case does not matter; you can also paste them all at once into the
   first field. A single wrong word is noticed — the seed carries a checksum.
2. **The channel backup**, if you have it: as a file, or straight from the
   configured WebDAV folder.

**What comes back.** Your on-chain balance in full; LND searches the chain 2500
addresses deep for it (LND's own default). Plus the settled balances from your
channels: LND forces the peers into a force close and brings the money onto the
chain. **The channels themselves are closed afterwards** — what is restored is
the money, not the operation. Amounts that were still in flight at the moment
of the loss do not come back; that is LND's own statement about this procedure.

**This needs a finished chain.** Before that the search finds nothing. The force
close additionally needs the usual lock periods — hours to days depending on the
peer.

**A warning that belongs with it.** The channel backup cannot be verified during
a restore: it is encrypted with a key from the seed, and only the finished
wallet knows that key. If it is the wrong file, LND will not start afterwards —
then you start again without it. Hence the section above: verify while the node
is still running.

## What is in the log

Four sources under **Log**, and none of them needs the Docker socket:

| Source | Contents |
|---|---|
| **SatoshiCortex** | What the application itself does. Transitions immediately (node gone, node back, chain finished), plus a progress line every ten minutes during the sync and one per hour in normal operation. |
| **bitcoind** | Core's own `debug.log`. **Careful: in UTC**, while the other sources show local time — the interface converts it. |
| **lnd** | Lightning, once it is set up. |
| **tor** | The onion service. |

Our own source is a ring buffer in memory, not a file: the last 2000 lines,
then the front falls off. At around 150 lines a day that carries over a
weekend. After a restart of the application it starts fresh — whatever should
persist is in the services' own files.

### Three lines in the Tor log that look like errors and are not

**`Your application (using socks5 to port 8333) is giving Tor only an IP
address.`**
That is this application's reachability check. To test your clearnet address
"from outside", it goes through Tor and hands over exactly the IP in question —
not a name. Tor warns here in general terms that an application might resolve
names itself and send DNS queries around the Tor network. Here no name is
involved at all, so there is nothing to leak. The line appears after every
check of your clearnet address.

**`Closed 1 streams for service [scrubbed].onion for reason resolve failed.`**
Single streams, every few minutes: bitcoind works through onion addresses from
its peer list, and some of the nodes behind them no longer exist. Normal
operation of any Tor-capable Bitcoin node.

**The same message, but FOUR at once, or
`Tried for 120 seconds to get a connection to [scrubbed]:9911`**
That is something else: LND's watchtower client failing to reach a configured
tower. It always appears in fours, because LND keeps its own client per channel
type. `resolve failed` here does not mean "busy" but: this .onion has no
descriptor in the directory at all — the service no longer exists. Look under
**Lightning → Watchtowers** to see which entry it is, and remove it.

Deliberately NOT logged is *"bitcoind is busy"*. Core holds a lock while writing
out the chainstate, and queries then wait; measured on 2026-08-28 this affected
roughly one in five calls during the sync. That is the normal state of a
working machine. If it were in the log, the real outages would drown in it.

## When something is stuck

**A service does not start**
It is probably still waiting for its configuration — that is normal as long as
the wizard has not been completed. `docker compose logs <service>` shows it.

**The web interface is unreachable**
Check `WEBUI_PORT` in the `.env` and whether the port is already occupied.

**The initial setup seems to hang**
Progress grows very slowly towards the end, which is deceptive. The overview
shows the block height — as long as that is rising, it is working. Safer still:
under **Log → SatoshiCortex** a line with height, percentage and speed appears
every ten minutes. If it says *"no progress for N minutes"*, it really is
stuck.

**`docker compose up` reports "Pool overlaps with other one on this address space"**
Another network on your machine already occupies `10.83.33.0/24`. In the `.env`
set `NETWORK_PREFIX` to a different free private /24 (for example `10.84.33`)
and start again. See *The container network*.

**An .onion reports "refused" under *Reachability***
Tor found the service, nobody accepts behind it. Usually the service is simply
not started (LND before unlocking accepts no connections yet). Otherwise look
under *Log → Tor* to see whether Tor was able to create the onion services.

**The disk is filling up**
The chain grows ~85 GB per year. The overview warns in good time; after that,
move `DATA_BULK` to a larger location.

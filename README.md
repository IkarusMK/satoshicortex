<p align="center">
  <img src="assets/banner.svg" width="100%"
       alt="SatoshiCortex — your own Bitcoin and Lightning node, in the middle of the network">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache_2.0-f7931a"></a>
  <a href="https://github.com/IkarusMK/satoshicortex/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/IkarusMK/satoshicortex?sort=semver&color=fbbf24"></a>
  <a href="https://github.com/IkarusMK/satoshicortex/actions/workflows/check.yml"><img alt="Checks" src="https://github.com/IkarusMK/satoshicortex/actions/workflows/check.yml/badge.svg"></a>
  <img alt="Bitcoin Core 31.1" src="https://img.shields.io/badge/Bitcoin_Core-31.1-f7931a">
  <img alt="LND v0.21.8-beta" src="https://img.shields.io/badge/LND-v0.21.8--beta-fbbf24">
  <img alt="No Docker socket" src="https://img.shields.io/badge/Docker_socket-none-2ea043">
  <img alt="Self-hosted" src="https://img.shields.io/badge/self--hosted-yes-2ea043">
  <a href="https://buymeacoffee.com/ikarusmk"><img alt="Buy me a coffee" src="https://img.shields.io/badge/Buy_me_a_coffee-ikarusmk-fbbf24?logo=buymeacoffee&logoColor=black"></a>
</p>

<p align="center"><b>A full Bitcoin and Lightning node that takes part in the network — and shows you what only your own node can know.</b></p>

SatoshiCortex is **not another self-hosted block explorer.** It is a complete
Bitcoin and Lightning node, packaged so that a person who has never edited a
`bitcoin.conf` can run one — and built so that the node is a **contributing
member** of both networks rather than a spectator.

Two ideas carry the whole project:

1. **It takes part.** Reachable from the internet, un-pruned, serving BIP158
   filters to light wallets, bridging Tor and clearnet, routing Lightning
   payments for strangers and watching other people's channels.
2. **It shows what only it can know.** Your mempool with its real purge
   feerate. Your own first-seen timestamps. Why *your* Lightning route failed.
   No public explorer can answer those, because they are not questions about
   Bitcoin — they are questions about **your** node.

> [!WARNING]
> SatoshiCortex manages real money in a hot wallet on a machine that is
> reachable from the internet. The software comes with **no warranty of any
> kind**. Your keys are your responsibility. Choose an amount whose total loss
> you could live with.

## Highlights

**⚡ A node that contributes, not just observes**
- **Reachable** on port 8333 — the majority of Bitcoin nodes are not, and sit
  behind NAT taking without giving
- **Archive node** (`prune=0`) — serves newcomers the chain from block 0
- **Block filter server** (`blockfilterindex` + `peerblockfilters`) — light
  wallets can ask *you* instead of a corporate server
- **Tor bridge** — clearnet stays on, so Tor-only nodes reach the rest
- **Lightning routing** with public channels, and a **watchtower** that
  protects channels belonging to people you will never meet
- **Solo mining against your own node, with Stratum V2** — a miner on your home
  network gets its work straight from *your* bitcoind and hands a found block
  back to it. No pool in between, no fee: the whole reward goes to your own
  address. The connection is encrypted, and the miner checks that it is talking
  to your pool. The page shows what a mining pool shows, and says honestly what
  the odds are: for a small miner, a lottery ticket. Our own two miners speak
  Stratum V2: [SatoshiNerd](https://github.com/IkarusMK/SatoshiNerd), firmware
  for the NerdMiner V2, and
  [SatoshiMiner](https://github.com/IkarusMK/SatoshiMiner), which lets a MacBook
  play along while nobody uses it

**🔭 What only your own node knows**
- **Your mempool, not "the" mempool** — real policy, so you see the actual
  purge feerate your transaction has to survive
- **First-seen timestamps** over `zmqpubsequence` with a monotonic counter, so
  lost messages are detectable — and the **dwell time** of every transaction
  falls out of it
- **The cluster-mempool feerate diagram** from Core 31 — the curve miners
  optimise against, and the measure every RBF replacement is judged by. No
  public explorer shows it.
- **Why a Lightning route failed** — not just *that* it did, but the wire
  failure code, so the dashboard becomes an operating tool
- **Every waiting transaction as a tile**, sorted into the blocks it would land
  in next, with the moment your node first saw it
- **Who found the blocks you recorded**, and how long their transactions waited
  with *you* before they were mined
- **Look up any block, track any transaction, check any address's balance** —
  answered by your own chain, so nobody learns what you asked

**🧭 Lightning you operate from the browser**
- **Pay and receive** — an invoice shows as a QR code and says by itself the
  moment it is paid; you can withdraw it, or look up any older one
- **Move liquidity between your own channels**, with the peer's limit shown
  before you press and the outcome followed up by itself
- **Fees per channel, measured against the network** — what the network
  charges today (median and spread, from your own graph), and if you want an
  automation that prices **each channel by its fill level**: cheaper where your
  side is full, dearer where it runs dry. The anchor is **what other nodes
  charge to reach that channel's peer** — a peer many payments head for is
  worth more than the middle of the network — and until enough of that has
  been measured, the network median, held inside its four-week band. It
  decides on the 24- or 72-hour average, never on a snapshot, and touches a
  channel at most once a day (or every three days). It never moves money —
  rebalancing stays a button you press, with your PIN
- **A discount on the way back** — when a channel runs nearly empty on your
  side, the automation makes payments *into* it cheaper with a negative
  inbound fee (LND 0.18 and later). Routes through it get picked more often,
  and every one of them refills it. You can also fix the discount per
  channel; a fixed one, or one set outside the application, is left alone
- **A maximum per payment for each channel** (max HTLC), fixed by hand or
  following the fill level, checked against what LND allows for that channel
- **Earnings per channel** — fees earned against what the channel cost to open,
  rebalance and close, per 7, 30 or 90 days or since the start, with a monthly
  chart and the closed channels' final balance
- **Missed forwards** — per channel, what failed on *your* side in the last 7,
  30 or 60 days: too little on your side, above your maximum per payment, or
  the channel not usable at the time — with the amount and the fee that was
  on offer. Probes count too, so it shows where the demand is, not what you
  surely lost
- **Suggestions for new channels, from your own graph** — for every node in
  it: how many nodes it would bring newly within your reach, whether it looks
  like a **sink** (money flows towards it) or a **source** (money comes from
  it), its size and its fees. Only nodes with at least 10 channels and 90
  days behind them, sortable four ways, one button away from the channel
  form, and nobody learns which nodes you looked at
- **My network** — a tab of its own: your node in the middle, your peers
  around it with a ring showing how much of each channel's balance is on your
  side, and the twelve best suggestions on an outer ring, with arcs to the
  peers they already have a channel with. You see at a glance whether a new
  channel opens new routes or runs parallel to one you have. Tap a point and
  it lights up with everything it is connected to, and a card gives its
  figures — for a peer the forwards and earnings of the last 30 days and the
  missed ones, for a suggestion what it would bring within reach and which of
  your peers it already knows
- **A watchtower both ways** — your node watches strangers' channels, and you
  can check whether the towers you rely on actually cover yours
- **Channel backup to your own WebDAV** (Nextcloud or any other), pushed on
  every channel change — and checkable: hand in a copy, and LND says whether it
  is intact and belongs to this node
- **Restore** from the twenty-four words and the channel backup, and choose how
  the wallet opens after a restart: by hand, remembered while the app runs, or
  by itself

**🌍 A world map of the network you are actually in**
- Every peer and every Lightning channel partner placed on the map, with
  connection lines running from **your** node outward
- **Click any country** to zoom into its regions — states, cantons, provinces
  — for all 241 countries, not just a favoured few
- Resolved locally against a bundled IP-to-place table: **no lookup service,
  no API key, nothing leaves the machine**

**📰 Bitcoin news, without being counted**
- A curated feed of **37 measured sources in 12 languages**, with 85 countries
  mapped to a language — because there is no Algerian Bitcoin press, but there
  is a French one, and Algeria reads French
- The Bitcoin **price with history** (24 h to 5 years, USD/EUR/GBP), with a
  crosshair that reads out time, price and the day's range
- **Everything fetched over Tor.** A feed reader on your own machine tells
  every publisher daily that someone at this address follows Bitcoin — and
  over months, when they are awake
- **No remote images, ever** — a thumbnail from a publisher's server is a
  tracking pixel that would undo the Tor detour in the same second

**📱 Your node in your pocket — on your terms**
- **Zeus on your phone**, connected over **Tor** or over **your router's VPN**
  — the only two routes on offer. Nothing is opened to the internet.
- **Every device gets its own key**, with the permissions you choose: view,
  receive, pay over Lightning, or full. Each one can be revoked on its own, at
  once, without touching any other.
- The key is shown **once**, as a QR code and as text, and never stored. Even
  *full* may not issue new keys, so a stolen phone cannot mint itself a
  replacement that survives its revocation.
- **BitBoxApp and Trezor Suite over Electrum** — built into the application,
  with no extra container and no address index. Register an account by its
  **public** key; Bitcoin Core follows it as a watch-only wallet, and the app
  sees balance and history from your own node. Signing stays on the device.
- Sparrow uses the same tab: bitcoind as its backend, released for your home
  network only.

**📦 Set up by a wizard, not by a manual**
- `cp example.env .env` → `docker compose up -d` → open the browser. That is
  the whole procedure.
- The wizard checks free space, sizes the performance limits, **tests your
  port forwarding live**, and explains what the upload budget really means
- Everything that used to be handwork happens inside the application: RPC
  credentials, directory layout, `bitcoin.conf`, waking the services in order
- **German and English**, switchable at any moment

**🔒 Built for a machine that holds keys**
- **No Docker socket.** On a device with a wallet that is equivalent to root.
  Services are woken through config files instead — and a service can be
  switched off by taking its permission away.
- **A PIN guards every step with consequences.** Sending on-chain, opening and
  closing a channel, paying an invoice, moving liquidity between your own
  channels, issuing or revoking a key for an external wallet and deleting the
  wallet all ask for it, and it is checked *before* anything else. No PIN set
  up? Then the same field asks for your account password — a signed-in
  session alone never moves money. Five wrong tries lock it for fifteen
  minutes — for that session only, so a stolen one cannot lock you out; the
  counter lives in a file and survives a restart. Setting it up requires the
  account password, so a hijacked session cannot hand itself the key.
- **HTTPS out of the box.** Next to the plain port (3333, unchanged for your
  reverse proxy) the interface answers over HTTPS on 3334 with a certificate
  the node makes for itself. Compare the fingerprint the interface shows on
  your first visit, accept, done.
- **The application can send on-chain — and that is a deliberate trade.** Its
  macaroon carries `onchain:write`, because a wallet you cannot get out of is
  not a wallet. LND grants *SendCoins* and *OpenChannel* on that same
  permission and does not separate them, and a macaroon knows no amount limit.
  For anyone holding the **disk** this changes nothing — LND's own
  `admin.macaroon` sits there anyway. For a hijacked **session** it changes
  everything, and that is what the PIN is for.
- **What the macaroon still may not do:** `macaroon`, `signer`, `walletrpc`.
  Whoever can bake macaroons can grant themselves anything — that would be
  `admin` by another road. A test keeps the list honest.
- **Paying over Lightning uses `offchain:write` — also a deliberate trade.**
  LND hangs *SendPaymentV2* on the same permission as channel fees, so the
  macaroon that sets fees can also pay. The application uses it to pay
  invoices, to move liquidity between its own channels and to open channels —
  all behind the PIN. Whoever holds the macaroon **file** could pay without
  one, but then they hold the disk, and `admin.macaroon` with it.
- Own images only, **built from official releases with signature
  verification** — Core against at least three independent Guix builder
  signatures, LND against Lightning Labs' pinned key, Tor from the project's
  own APT repository
- The wallet seed goes **on paper**, with a forced read-back. Never to disk,
  never into a vault, never into a chat.
- **Sign in with [Pocket ID](https://pocket-id.org) or any OIDC provider** —
  passkeys instead of a password, and SatoshiCortex speaks OpenID Connect
  itself, so there is no second login form behind the first one. Your provider
  decides who may in. The local account stays as an emergency door that only
  opens on your own network.
  [How to set it up →](#protect-it-with-pocket-id-or-any-oidc-provider)

## How it works

```
               Bitcoin network        Lightning network
                      │ 8333 · .onion         │ 9735 · .onion
                      │                       │
 Sparrow ── RPC ──► bitcoind                 LND ◄── REST ── Zeus (VPN)
                     ▲   │                   ▲ ▲
             RPC/ZMQ │   │              REST │ └── REST ── Tor ◄── Zeus (Tor)
                     │   ▼                   │
             SatoshiCortex (app, :3333) ─────┘
             writes the config of every service
                     ▲
                     └── Electrum (LAN · .onion) ◄── BitBoxApp · Trezor Suite

 your miners ── Stratum V2 (LAN, :3335) ──► pool ── IPC socket ──► bitcoind
```

**Five containers**: `app`, `bitcoind`, `lnd`, `tor` — and `pool`, which
stays idle until you switch mining on. That is all — the news feed, the price
ticker, the map and the analysis all run as background tasks **inside** the
application, not as extra services.

**Solo mining** runs through `pool`: the pool of the Stratum V2 project,
[sv2-apps](https://github.com/stratum-mining/sv2-apps), built from a pinned
commit with a correction of our own ([images/pool/patches](images/pool/patches)).
It gets its block templates from your node through Bitcoin Core's mining
interface, a socket in the data folder, and hands a found block back the same
way. No fee, nothing reported to anyone else's server. Tested end to end in
CI: a miner speaking Stratum V2 finds blocks on regtest through the real image,
a full one included, and the whole reward lands at the address from the
settings — also when the miner vanishes at that very moment or `bitcoind`
crashes.

Sparrow connects straight to Bitcoin Core (Settings → Server → Bitcoin Core),
and with `txindex` it gains functions that would otherwise need an Electrum
server.

**BitBoxApp and Trezor Suite speak only Electrum** — so SatoshiCortex answers
it itself, under *External wallets*. There is no electrs and no index over the
whole chain: you register an account by its **public** key (xpub, ypub or
zpub), Bitcoin Core follows it as a watch-only wallet, and the search through
the chain uses the block filters the node builds anyway. Accounts you have not
registered show as empty. Both apps pin Electrum protocol 1.4 — the version
electrs speaks too — and a daily check reads their sources and fails the
moment either asks for something this service does not answer.
**What is tested.** Trezor Suite on a real device: balance, history and a
payment signed on the device and sent through the node, over the home
network. The BitBoxApp with BitBox's own connection code — its Electrum library
and the app's certificate, header and merkle checks — against a real Bitcoin
Core; with a BitBox02 itself not yet. Reports are welcome.

How to connect each app — menu by menu, over the home network or Tor — is in
the [GUIDE](GUIDE.md#connecting-the-apps-step-by-step). The card in the
interface shows the finished line for each app, ready to copy.

A phone wallet can attach: **Zeus**, under *External wallets*, over Tor or
over your router's VPN — nothing else. Every device gets its own key with the
permissions you choose (view, receive, pay over Lightning, or full), and you
can revoke each one on its own. Off until you add a device. One thing to know
before choosing "full": an LND macaroon cannot carry a spending limit, so a
key that may move money may move all of it.

Open to the internet: **8333** and **9735** — the two ports that are *supposed*
to be open, because they are how you take part. On the LAN: **3333** for the
web interface, and **3334** for the same interface over HTTPS. Four more only
if you switch them on: bitcoind's RPC for Sparrow, the Electrum port for
BitBoxApp and Trezor Suite, LND's REST port for the VPN route to Zeus, and
**3335** for your miners, which answers once you switch mining on. Never
forward any of them in your router. The Tor routes need no open port — Tor
gives Zeus and the Electrum service onion addresses of their own. ZMQ and gRPC never leave
the compose network.

**Tor holds the onion services itself.** Three of them — Bitcoin, Lightning and
the watchtower, each with its own address, plus one for Zeus while a phone
uses the Tor route and one for the Electrum service while it is switched on —
defined in Tor's own configuration and pointing at the fixed addresses of
`bitcoind`, `lnd` and `app` in the compose network. Tor recreates them on every start, whoever restarts when, and there is
no Tor control port at all. Letting bitcoind and LND create them through
that control port without naming a target, so Tor forwarded to `127.0.0.1` in
*its own* container, where nothing listens: the addresses were announced and
unreachable. *Node → Reachability* now measures all three from outside.

## What it looks like

Dark, dense, tabular — built to be read at a glance, not to be pretty in a
screenshot. German and English, switchable at any moment; the toggle sits top
right.

**The overview.** Chain progress, whether your miners are running, the price,
your balance split three ways, Lightning state, the block pace up to the next
halving, and what your node contributes to the network.

<p align="center">
  <img src="assets/screenshots/10-overview.png" width="90%"
       alt="Overview: chain progress, mining with active miners and hash rate, price, balance, Lightning state, block time, participation and services">
</p>

**What your node gives back.** Connections by network, what it has served and
to whom — blocks, transactions, filters for light wallets — and the addresses
it can be reached at.

<p align="center">
  <img src="assets/screenshots/21-network.png" width="90%"
       alt="Network and contribution: connections by network, bytes served broken down by kind, reachable onion address">
</p>

**Your mempool, and the blocks it came from.** The next blocks as your own
node would build them, every waiting transaction as a tile — and for every
block recorded, which pool found it and how long its transactions waited with
you.

<p align="center">
  <img src="assets/screenshots/19-mempool.png" width="49%"
       alt="Mempool: the next blocks and every waiting transaction as a tile, one column per block">
  <img src="assets/screenshots/20-blocks.png" width="49%"
       alt="Blocks: pool, message, transactions already seen and dwell time per block">
</p>

**Solo mining.** One switch and your own address, then the values for your
miner, each with a copy button. Then your own pool, under a name you choose:
the hash rate over a day, a week or a month, every miner with its shares, the
network's difficulty, the blocks found — and the odds, worked out from your own
node. Your miner has to speak Stratum V2.

<p align="center">
  <img src="assets/screenshots/31-mining.png" width="49%"
       alt="Mining: the pool's name, the hash rate with a chart of the last 24 hours, shares, the Bitcoin network's difficulty, and every miner on its own line">
  <img src="assets/screenshots/32-mining-miners.png" width="49%"
       alt="Mining: the miners, the blocks found with the odds, the values for a miner with copy buttons, and the address for the reward">
</p>

**The world map.** Where the peers you are talking to actually sit, and where
your capital is tied up in channels. Below it the numbers only your own node
can give: what *your* mempool would put in the next block.

<p align="center">
  <img src="assets/screenshots/11-worldmap.png" width="90%"
       alt="World map with peer locations and channel partners, and a metrics bar with the next block, fees and difficulty">
</p>

**Your channels.** An overview on top — capacity, your side, the far side, what
the last 30 days earned net — and one row per channel below: the bar (with
everything on one side, the channel forwards nothing in that direction), the
fee and its automation step, the maximum per payment, how reachable the peer
was, and the net of the last 30 days.

<p align="center">
  <img src="assets/screenshots/13-channels.png" width="90%"
       alt="Channels: an overview with capacity, both sides and the net of the last 30 days, and one row per channel with balance bar, fee, maximum per payment, reachability and net">
</p>

**One channel, opened up.** A row unfolds into everything about that channel:
its balance, the fee and the maximum per payment — automatic or fixed, with
what the automation would set — what it has earned and cost since it was
opened, and the buttons that act on exactly this channel.

<p align="center">
  <img src="assets/screenshots/25-channel-detail.png" width="90%"
       alt="An unfolded channel row: state, steering of fee and maximum per payment, and earnings since opening, with buttons to rebalance, look at the node and close the channel">
</p>

**Your network, and where to grow it.** Your node in the middle, your peers
around it — the ring shows how much of each channel's balance is on your
side — and on the outer ring the twelve best candidates from the daily
measurement of your own graph. Pick one and it lights up together with the
peers it already has a channel with; the card beside it says what it would
bring within reach and leads straight to the form for opening the channel.

<p align="center">
  <img src="assets/screenshots/28-my-network.png" width="90%"
       alt="My network: your node in the middle, six peers on an inner ring with a balance ring each, twelve suggestions on the outer ring, one of them selected with its arcs to two peers highlighted, and a card with its figures, among them its smallest channel, and a button to open a channel">
</p>

**Suggestions for new channels.** Below the picture the full list, in the
order you chose — new routes, sinks, sources or size — with what each node
would bring, what it charges and the smallest channel it has today: the best
hint at how large a channel it accepts. Suggestions only: nothing is opened
that you did not pick yourself.

<p align="center">
  <img src="assets/screenshots/29-channel-suggestions.png" width="90%"
       alt="Suggestions for new channels: a ranked list, each node with its role, how many nodes it brings newly within reach, its size, its smallest channel, its fees and a button to open a channel">
</p>

**Earnings per channel.** The fee counts for the channel the payment left
through — that is where you sold liquidity. Costs are opening (if you opened
it), rebalancing (at the channel that was refilled) and closing. Per month as a
chart, per channel as a table, and how much each million sat of capacity
brings in a month.

<p align="center">
  <img src="assets/screenshots/24-earnings.png" width="90%"
       alt="Earnings: earned, costs, net and forwards for the chosen period, a monthly chart of earned against costs, and a table per channel">
</p>

**What went through your node.** Forwards, your own rebalancing, payments to
you and from you — kept apart, every reason LND gives in plain language, the
warning colour only where there is something to do. Probes are counted on
their own: someone checking that a route to you holds.

<p align="center">
  <img src="assets/screenshots/23-forwarding.png" width="90%"
       alt="What went through your node: what was turned down by direction and reason, and the latest events with amount, fee and route">
</p>

**Fees, measured against the network.** What the network charges today, from
your own graph, and the automation that prices each channel by its fill level —
decided on the average, never on the moment, at most once a day or every three
days. **Receiving** is an invoice with a QR code that tells you by itself when
it is paid.

<p align="center">
  <img src="assets/screenshots/18-fees.png" width="49%"
       alt="Fees: what the network charges, its distribution and four-week band, and the fee automation per channel with how often it may act">
  <img src="assets/screenshots/22-receive.png" width="49%"
       alt="Create a Lightning invoice: the invoice with its QR code, waiting for the payment">
</p>

**The wallet.** On-chain and in channels kept apart, each with the two buttons
that belong to it — deposit and send on-chain, create and pay an invoice over
Lightning. The channel reserve named, every transaction with its full id,
right under the balance.

<p align="center">
  <img src="assets/screenshots/14-wallet.png" width="90%"
       alt="Wallet: the balance in two blocks, on-chain and in channels, each with its own buttons, and the transactions right below">
</p>

**On the phone.** Every table turns into stacked rows with the column names
beside the values — no sideways scrolling, in any view. In *My network* the
card moves below the picture.

<p align="center">
  <img src="assets/screenshots/26-mobile-channels.png" width="32%"
       alt="The channel list on a phone: each channel with its bar, fee, maximum per payment, reachability and net, labelled">
  <img src="assets/screenshots/27-mobile-earnings.png" width="32%"
       alt="The earnings table on a phone: one block per channel, each value with its column name">
  <img src="assets/screenshots/30-mobile-my-network.png" width="32%"
       alt="My network on a phone: the picture of your peers and suggestions with the card for your own node below it">
</p>

**External wallets.** Zeus on your phone, over Tor or over your router's VPN.
Every device gets its own key with the permissions you pick, and each can be
revoked on its own — the page says plainly what a key cannot do: LND knows no
spending limit, and this page's PIN does not reach into Zeus.

<p align="center">
  <img src="assets/screenshots/15-external-wallets.png" width="49%"
       alt="External wallets: connect a device over Tor or VPN and choose its permissions">
  <img src="assets/screenshots/16-external-wallets-devices.png" width="49%"
       alt="Connected devices with their permission level and route, each with its own revoke button">
</p>

**The news feed.** Fetched exclusively over Tor, because otherwise every
publisher would learn that someone here runs a node. Images are never loaded —
a thumbnail from a foreign server is a tracking pixel.

<p align="center">
  <img src="assets/screenshots/12-news.png" width="90%"
       alt="News view with the price chart and a list of articles from selected sources">
</p>

### Setting it up

Seven steps, none of which assume you know Bitcoin. The one real decision is
how visible your node is — and there is deliberately **no default** for it.

<p align="center">
  <img src="assets/screenshots/01-welcome.png" width="49%"
       alt="Wizard step 1: what the node needs and what it gives back">
  <img src="assets/screenshots/04-network.png" width="49%"
       alt="Wizard step 4: Tor only, Tor and clearnet, or announce nothing">
</p>

<sub>The screens of the running node come from a demo instance: the real
interface, answered with made-up data — balances, channels, peers, addresses
and articles are invented, the channel partners are fictional. The setup
screens come from the real application with a simulated disk. More screens
under <a href="assets/screenshots/">assets/screenshots/</a>.</sub>

## Requirements

- **~1 TB of disk**, growing ~85 GB a year. Pruning is not an option: `txindex`
  needs the whole chain, and as an archive node this one serves newcomers the
  chain from block 0 — which far from every node can do.
- **A small fast disk helps** — but only ~25 GB of it. Blocks and the large
  indexes may live on the slow one. Only one disk? That works too; the initial
  sync just takes longer.
- **~4 GB RAM** in the default profile. A NAS usually runs other things, so CPU
  **and** memory are hard-capped per service, and you can lower the caps.
- **Two port forwards** in your router: 8333 and 9735, IPv4 and IPv6. The
  wizard explains what they do and tests live whether they arrive. A third,
  **9911**, is optional: it offers your watchtower over clearnet. With Tor
  the tower gets its own onion address and needs no forward.
- **Upload bandwidth.** 300 GB/month by default. Once the budget is spent the
  node stops serving *old* blocks — new blocks and transactions keep flowing
  normally, so you stay fully involved.
- **Only Docker.** No Python, no libraries, no system packages. Architectures:
  **amd64** and **arm64**, detected by the Dockerfiles themselves.

## Getting started

In short:

```sh
cp example.env .env      # a dozen values: paths, ports, limits
docker compose up -d
```

Then open `http://<your-server>:3333` — the default for `WEBUI_PORT` — and the
setup wizard takes it from there. The same interface answers encrypted on
port 3334 (`https://`, the node's own certificate — your browser asks once;
the interface shows the fingerprint to compare). Use that one whenever you
type your PIN or look at the seed words over the network.

**Note where the wizard starts.** It can only guide you from step 11 onward,
because until `docker compose up` has run, it isn't running either. Everything
before that is below. On a plain Linux box most of it takes care of itself; on
a NAS it does not, and that is where people get stuck.

### Phase 1 — Prepare the NAS

**1. Create the five directories by hand**, under your two mount points:

    <DATA_BULK>/blocks
    <DATA_BULK>/coreindex
    <DATA_FAST>/bitcoind
    <DATA_FAST>/tor
    <DATA_FAST>/config

NAS compose UIs (UGOS, Synology's Container Manager) check that every bind
mount path already exists and refuse to start otherwise — so the wizard never
gets the chance to create them itself. On the command line this never shows up,
because there Docker creates missing directories on its own.

Two more things: **not directly on the volume root** — UGOS and Synology turn a
directory there into a *shared* folder visible on the network, so use
`/volume1/docker/…` instead of `/volume1/…`. And all of them must be owned by
**UID 1000**, the identity the services run under.

**2. Check that the ports are free:**

```sh
sudo ss -tlnp | grep -E ':(3333|8333|9735)\b'
```

**4080 is the default port of the mempool.space UI** — and people who build
themselves a Bitcoin node often already run it. That is exactly why the default
here is **3333**. Some NAS UIs still display the port mapping even after the
bind failed, which makes the error look like broken software.

**3. Keep only ONE compose file in the project directory.** UGOS writes its own
`docker-compose.yaml` when deploying. If the shipped `docker-compose.yml` sits
next to it, that one wins — Docker searches in a fixed order and `.yml` comes
before `.yaml`. The wrong file gets deployed, **with no error, no container and
no log**.

### Phase 2 — Fill in the .env

**4.** `cp example.env .env`. A dozen values; nothing else is set by hand.

**5. Service identity.** `PUID=1000`, `PGID=1000` — but **on UGREEN and
Synology `PGID=10` belongs here**, because both keep users in the group `users`
with GID 10. Otherwise the block data ends up owned by a group the device does
not have.

**6. The two storage locations.** `DATA_BULK` large and slow (HDD, ~1 TB),
`DATA_FAST` small and fast (SSD, ~25 GB is enough). The shipped defaults point
into the same folder and therefore the same disk — fine for a first try, but on
a NAS with both an HDD and an SSD you give away the whole split, and the ~840 GB
chain may land on the small fast disk.

**7. Ports and resource caps.** `WEBUI_PORT=3333`, `BITCOIN_P2P_PORT=8333`,
`LIGHTNING_P2P_PORT=9735`. **No CPU value may exceed the machine's core count**
— otherwise that container refuses to start and Docker only says `range of CPUs
is from 0.01 to X` without naming the setting it means.

**8. Leave the versions pinned.** Pinned does not mean frozen: Renovate watches
those lines and the build checks daily for new Core and LND releases. **You**
decide when to apply one — there is a wallet on this machine, and an LND
database migration cannot be undone.

**Leave the container network alone, too.** `NETWORK_PREFIX=10.83.33` gives the
containers fixed addresses, and Tor forwards connections that arrive at your
onion addresses to exactly those. Change it only if `docker compose up` reports
*"Pool overlaps with other one on this address space"* — then another network
on your machine already uses that range; pick any other free private /24.

### Phase 3 — Start

**9.** `docker compose up -d`. All five containers start immediately — and
**wait**. Their configuration does not exist yet; it is written by the wizard.
Each service waits until `/config/<name>.conf` *and* `/config/<name>.ready`
exist. That detour exists on purpose: the obvious alternative is handing the
application the Docker socket, and on a machine holding a Lightning wallet that
is equivalent to root.

**10.** Open `http://<your-server>:3333`.

### Phase 4 — The wizard

**11. Click through the seven steps:** Welcome, Storage, Performance, Network
(*the important one — how visible your node is*), Wallet software, Account,
Done. None of them assume you know Bitcoin, and all of them can be changed
later under Settings.

**12. Step 5 needs two things, not one.** For wallet software on your LAN to
actually reach the node, both must be true: the permission in the wizard **and**
`RPC_BIND=0.0.0.0` in your `.env`. The port alone does nothing while
`rpcallowip` blocks it, and vice versa. No wallet is created inside the node and
no key is handed to it — **nobody can move money with this, because there are no
keys in the node.**

### Phase 5 — At the router

**13. Two port forwards, IPv4 and IPv6:** **8333** for Bitcoin, **9735** for
Lightning. Without 8333 the node has 8–10 outbound connections and only *takes*;
without 9735 you can only open outbound channels and are a dead end in the
graph. The wizard measures live whether anyone actually arrives — at the
addresses your node *announces*, which is the question that matters.

Optionally a third: **9911** for your watchtower. With Tor it is not needed —
Tor offers the tower under an onion address of its own. Forward it only if you
also want to offer the tower over clearnet; it is announced that way only in
"Tor and clearnet" mode.

**Over Tor, no forward is needed at all.** In "Tor only" mode your node is
reachable for Bitcoin, Lightning and the watchtower without a single open port
— through the three onion addresses Tor creates.

### Phase 6 — Wait, and then

**14. The initial sync runs in the background**, days to weeks depending on the
machine — the chain is past block 960,000, and with its indexes it fills the
roughly 950 GB the wizard recommends. It survives restarts.
Near the end progress grows very slowly, which looks like a hang: as long as the
block height rises, it is working. Under **Logs → SatoshiCortex** a line with
height, share and speed appears every ten minutes.

**15. Set up Lightning once the chain is there.** The overview says so itself.
No second deployment — `lnd` was running and waiting the whole time. Then the
guided flow: create the wallet, **seed on paper** with a forced read-back,
channel backup, alias, first channels. SatoshiCortex never stores those
twenty-four words — not in a file, not in a log, not in its state.

**Beyond that, nothing else is left to do by hand.** No config files to copy, no
password hashes to generate, no permissions to set.

For the internals: [GUIDE.md](GUIDE.md).

Working on this with a coding agent? [AGENTS.md](AGENTS.md) states the
conventions that are easy to mistake for accidents — the source is German on
purpose, every number comes from your own node, and there is no Docker
socket.

## Protect it with Pocket ID (or any OIDC provider)

By default you sign in with a local account. If you run your own OIDC provider
you can sign in with that instead — SatoshiCortex speaks OpenID Connect
**itself**, so there is no second login form behind the first one.

It was built against [Pocket ID](https://pocket-id.org) (passkeys, no
passwords), but nothing here is specific to it: every address is read from the
provider's discovery document, so Authentik, Keycloak and friends work the
same way.

**In your provider**, create an OIDC client and set:

| Field | Value |
|---|---|
| Callback URL | `https://<your-satcortex-domain>/api/anmeldung/oidc/callback` |
| Public client | **on** |
| PKCE | **on** |
| Allowed groups | whoever may sign in — see below |

**In your `.env`:**

```sh
OIDC_ISSUER=https://<your-provider-domain>
OIDC_CLIENT_ID=<from your provider>
OIDC_REDIRECT_URL=https://<your-satcortex-domain>/api/anmeldung/oidc/callback
TLS_EXTERN=true          # a reverse proxy in front terminates TLS
```

`OIDC_CLIENT_SECRET` stays empty for a public client. Pocket ID does not issue
one at all — public clients authenticate with PKCE instead of a shared secret,
and SatoshiCortex always sends PKCE. If your provider *does* issue a secret,
put it in and it will be used.

The login page then offers **Sign in with …** and the password form moves out
of the way.

### Who may sign in

**Your provider decides, not SatoshiCortex.** In Pocket ID a new client allows
*nobody* until you clear a group for it. Keeping a second list of names here
would only be a second truth that drifts from the first one. The flip side:
SatoshiCortex checks no group or claim of its own — a client that is open to
every user of your provider lets every one of them in. Restrict it to your
group.

### The emergency door

This machine holds a hot wallet. Being locked out of it is not an acceptable
state, so the local account stays — but with the identity provider configured
it only accepts a password from requests that **did not come through a reverse
proxy**.

From the internet there is genuinely only your provider. On your own network
the door back in stays open, for the day the provider is down or a passkey is
lost — open it by the server's **IP address and port** (`http://` on 3333 or
`https://` on 3334). Opened by your public domain name, even from home, it
counts as "through the proxy" and stays shut; so does a request that carries
any forwarding header, or one that arrives from the host itself, where a
host-network proxy sits. When in doubt the door stays closed — a reverse proxy
that forwards no header at all can no longer open it by accident.

This rests on one assumption: **do not forward the web UI port to the
internet.** Only 8333, 9735 and optionally 9911 belong out there.

### If sign-in loops back to the login page

Every failure is redirected back with a reason (`?anmeldung=…`) and written to
the app log:

| What you see | Usually means |
|---|---|
| `redirect_uri … is not registered` | the callback URL in your provider and `OIDC_REDIRECT_URL` are not identical — they are compared character by character |
| back at the login page, no obvious error | client is **not** marked public while `OIDC_CLIENT_SECRET` is empty |
| `?anmeldung=abgelehnt` | the account is in no group cleared for this client |
| `?anmeldung=abgelaufen` | the attempt took longer than 10 minutes, or the link was opened twice |
| `Ausweis nicht angenommen` in the log | the provider's answer is quoted there in full |

## Contributing

Issues and pull requests are welcome. Two things to know before you start:

- **The comments are in German**, and they explain *why* rather than *what* —
  usually including the measurement or the failure that led to the decision.
  Keep that habit and your patch will fit right in.
- **Every guard is verified by re-introducing the bug it guards against.** A
  test that stays green when the fault is put back is not a test.

Everything runs locally:

```sh
cd app/backend && python3 -m pytest        # unit, API and interface tests
python3 tools/i18n_pruefen.py              # translation completeness
python3 tools/quellen_pruefen.py           # measure the news sources
node --check app/web/app.js
```

### Pulling a release

Images are built by CI and published to GHCR. Set `SATCORTEX_VERSION` in your
`.env` — `latest`, or a pinned version:

```sh
docker compose pull && docker compose up -d
```

**Updating the app does not take your node offline.** `app` depends on no
other service, so only that container is replaced: `bitcoind` and `lnd` keep
running, channels stay open, forwards keep flowing — the web interface is gone
for a few seconds. Only an **LND** update restarts the Lightning node itself
(a minute or two, longer on a database migration), and only a **Bitcoin Core**
update restarts the chain node. The guide has a table of what costs what.

### Verifying what you pull

This project verifies the signatures of Bitcoin Core and LND before it uses
them. You can do the same with ours: every image built from a release carries
a **signed build provenance** — "built by this workflow, from this commit" —
signed through GitHub and Sigstore, with no long-lived key that could leak.

```sh
gh attestation verify oci://ghcr.io/ikarusmk/satcortex:<version> --owner IkarusMK
```

The same works for `satcortex-bitcoind`, `satcortex-lnd` and `satcortex-tor`.
It fails loudly if the image was not built by this repository's workflow.
Releases up to and including 1.2.1 were built before this was in place and
carry no provenance.

## Support ☕

SatoshiCortex is free and open source, and it will stay that way — no paid
tier, no features held back.

If it keeps your node running and you feel like saying thanks, a coffee is
always gladly received:

<p align="center">
  <a href="https://buymeacoffee.com/ikarusmk"><img alt="Buy me a coffee"
     src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" height="48"></a>
</p>

Not in the mood for coffee? These help just as much:

- ⭐ **A star** — so other node runners find the project.
- 🐛 **An issue** — when something is wrong, unclear or could be better.
- 💬 **A word to a friend** — who has been meaning to run their own node.

## License

Apache-2.0 — see [LICENSE](LICENSE).

The repository contains **no third-party code**: the Dockerfiles *download*
the official binaries at build time and verify their signatures. Attribution
for what the published images contain is in
[THIRD-PARTY-LICENSES.md](THIRD-PARTY-LICENSES.md).

Built on Bitcoin Core, LND and Tor. Authorship of those is not claimed.

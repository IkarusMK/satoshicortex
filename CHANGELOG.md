# Changelog

All notable changes to SatoshiCortex. Format loosely after
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versioning after
[SemVer](https://semver.org/).

## [2.1.0] — 2027-01-01

The chart on the Mining page is there from the first minute, and the overview
shows whether you are mining. Nothing to do after the update. The way the images
are built has changed, so all of them are built anew; each service can restart
once when you redeploy.

### Added

- **Mining on the overview.** One line below the sync status: whether mining is
  running, how many miners are active, and the hash rate. A click opens the
  Mining page. If something is missing, the line says what. It only shows up
  when mining is switched on.

### Changed: the hash rate chart

- **It is there right away.** After an update, or with a new miner, a sentence
  stood in its place for up to half an hour and looked as if the chart had been
  removed. Now the axes are there from the start, and the first point appears
  as soon as there is a hash rate.
- **It grows with the recording.** As long as less has been recorded than the
  chosen period, the axis covers only what is there. Below the chart it says
  since when.
- **It reaches up to now.** The dot at the end of the 24-hour curve is the
  number at the top.

### Fixed

- The first point of the curve was too low. A miner that connects in the middle
  of a ten-minute step was still divided by the full ten minutes.
- If no miner had been running for longer than the chosen period, the page said
  the history was just starting. Now it says that no share came in.
- **`latest` of Bitcoin Core and LND went backwards.** Every release built the
  tested versions from `example.env` again and moved `latest` along with them;
  2.0.0 took it from Core 32.2 back to 31.1 and from LND 0.22.0 back to 0.21.8.
  It now follows the newest official release. If your `.env` names a fixed
  version, as `example.env` does, you were not affected.

## [2.0.0] — 2027-01-01

The mining pool speaks Stratum V2, and the Mining page is new from top to
bottom. **Your miner needs firmware that speaks Stratum V2.** A miner that only
speaks V1 gets no work after this update; if yours cannot do V2 yet, stay on
1.12.0. That is why the version jumps to 2. If you do not mine, there is
nothing to do.

### After the update

1. Take the new `docker-compose.yml` and redeploy, or run `docker compose pull`
   before `docker compose up -d`. `bitcoind` has to be updated too, even if its
   version number stays the same: the pool needs a part of Bitcoin Core that the
   image did not contain before. It restarts once.
2. Enter your Bitcoin address for the reward on the Mining page. Until now it
   was in each miner. Without it the pool takes no miner.
3. Put the new values from the page into each miner: server, port and the key
   of your pool. The port is still 3335.

The history of the old pool is not carried over.

### Changed: Stratum V2 instead of V1

- **The pool is `pool_sv2`** from the Stratum V2 project (sv2-apps 0.10.0), in
  place of public-pool. The connection to the miner is encrypted, and the miner
  recognises your pool by its key.
- **Two miners of our own speak it:**
  [SatoshiNerd](https://github.com/IkarusMK/SatoshiNerd) for the NerdMiner V2
  and [SatoshiMiner](https://github.com/IkarusMK/SatoshiMiner) 1.6 for the
  MacBook.
- **Work comes straight from Bitcoin Core** through its mining interface, a
  socket in the data folder. The separate RPC login for mining is gone; what
  that means is in *SECURITY.md*.

### Added: a pool page worth the name

- **The pool at a glance:** hash rate with its history over 24 hours, 7 or 30
  days, accepted and rejected shares, the best share, active miners.
- **The Bitcoin network:** difficulty, next adjustment, the network's hash
  rate, height, and what the next block would pay.
- **Every miner on its own line,** with the reason if shares are rejected.
- **Blocks found,** from "being submitted" to "spendable".
- **A warning if the address in a miner has a typo.** The pool takes such a
  miner without a word, and its finds go to the address from the settings.

### Changed: redeploying fetches a rebuilt `bitcoind`

The image carries Bitcoin Core's version number, so a rebuilt one has the same
name as before, and redeploying kept the old one. The service now has
`pull_policy: always`, like the application, Tor and the pool. `bitcoind` only
restarts if the image really changed.

### Fixed: a found block survives a crash of Bitcoin Core

pool_sv2 writes a found block to disk only after Bitcoin Core has accepted it.
If Core crashed at that moment, the block was gone although the miner had been
told "accepted". Our image corrects that (`images/pool/patches`): the block is
on disk as soon as the pool has it, and the application hands it in until your
node has taken it.

## [1.12.0] — 2026-12-31

The Mining page shows the right hash rate, and looks like the page of a mining
pool: a name of your own, a chart of the last 24 hours or seven days, and a
list of your devices. The mining image and the application image change:
nothing to do after the update.

### Fixed: the hash rate was too high

The page could show half as much again as the miner itself. The number comes
from public-pool, and three things were wrong with it; they are corrected in
our image (`images/pool/patches`).

- **Counted from the first share.** public-pool counted the first share but
  started the clock only when it came in. Right after connecting, that made
  the number up to twice as high.
- **Averaged over up to an hour** instead of ten to twenty minutes. The number
  jumped by a fifth up and down all the time; now it settles to within about
  10 %. A miner whose speed doubles or halves shows it within a quarter of an
  hour, smaller changes take up to an hour.
- **Every device counts once.** A miner that vanished without saying goodbye
  stayed in the sum for up to ten minutes, and was in it twice when it came
  back. Now it drops out after three. After a restart of the mining service the
  devices from before no longer stand next to the same ones reconnecting.

A device whose hash rate is not measured yet says so instead of showing zero.
The hash rate remains an estimate from the shares; the miner itself knows it
more exactly.

### New: your pool has a name

*Rename* on the Mining page gives your pool a name of its own, up to 32
characters. If your miner finds a block, that name is in it, for good and
visible to everyone. Without one it stays "SatoshiCortex". Saving restarts the
mining service once; the miners reconnect by themselves.

### New: hash rate history and device list

- **A chart** of the last 24 hours or seven days. Breaks show as zero. Point at
  it, or use the arrow keys, to read a single value. The seven days fill up
  from this update on.
- **A line per device** with its hash rate now, its average over 24 hours, its
  best and its last share. A device that was here within the last day stays in
  the list and is marked as not connected.

## [1.11.1] — 2026-12-31

Solo mining no longer loses a found block when something goes wrong at that
moment, and a miner gets its work without waiting. The mining image and the
application image change: nothing to do after the update.

### Fixed: a found block is not lost any more

The mining service is public-pool. We ran it through full blocks and through
failures on a test chain and found six weak spots; they are corrected in our
image (`images/pool/patches`).

- **The block goes out first.** public-pool answered the miner and submitted
  the block afterwards. If the miner's connection was reset at that moment, the
  block was never submitted.
- **It keeps trying.** If bitcoind does not answer, because it is restarting for
  instance, the block is offered again until it does, for up to an hour.
- **No valid work is thrown away.** When bitcoind reported a new block a few
  seconds late, the service dropped jobs that were already up to date. A block
  found on one of them was refused.
- **Work right after a restart.** After every restart of bitcoind a miner got no
  work until the next block, ten minutes on average. Now it takes seconds. A
  miner that reconnects at once no longer waits a minute either.
- **Blocks found** lists only blocks your node accepted. A rejected one was
  listed as well.
- **No crash** when several shares arrive within the same millisecond.

CI now mines full blocks, also the way a Bitaxe does, and goes through these
failures on every build of the image.

## [1.11.0] — 2026-12-17

Rebalancing gets enough time, says where it got stuck and lets you set what it
may cost. Two channels to the same peer now cost the same. Only the application
image changes: nothing to do after the update.

### Improved: rebalancing searches long enough, and says where it got stuck

A rebalance was given one minute, the time for paying an invoice. When that
ran out the app said "no round trip could be found", with LND's raw code
behind it. That was wrong: LND had found more routes to try and ran out of
time.

- **Five minutes, in the background.** The request answers right away and the
  search runs on the server. You can leave the page; on return it shows how far
  the search is, or how it ended.
- **A maximum fee you can see and set.** The limit of 1 % of the amount, at
  least 5 sat, has always applied but was shown nowhere. The form now has a
  field for it. Left empty, that limit still applies.
- **Smaller amounts, if you want them.** Tick *Also try smaller amounts* and
  the search goes on with half the amount, then a quarter, when the whole does
  not get through. It moves money once at most, and the maximum fee shrinks in
  proportion. Off by default.
- **Where it got stuck.** The number of routes tried, and how many failed at
  your own channel, right after the peer you leave through, along the way, or
  just before the peer you come back through.
- **Plain sentences** instead of `FAILURE_REASON_TIMEOUT`.

As before, nothing is sent a second time while the outcome of a payment is
open. Paying an invoice keeps its one minute.

`POST /api/lightning/umschichten` now returns as soon as the search has
started; the progress and the result are at
`GET /api/lightning/umschichten/stand`.

### Fixed: two channels to the same peer got two different fees

The automation looked at every channel on its own. With a full channel and an
empty one to the same peer it made the empty one expensive, and with it both:
whoever routes through your node reckons with the dearest of your channels to a
neighbour. Automatic channels to the same peer now follow the fullest of them
and change together. The maximum per payment stays per channel, and channels
set to *fixed* are not touched.

### Fixed: your own failed rebalancing showed up as someone else's payment

Under *What went through your node*, a rebalance that had failed was listed as
a payment to you. LND forgets the attempts of a payment once it has failed, and
the list relied on them. The app now keeps its own record, as long as the rest
of that list. Rebalances that failed before this update keep their old label.

### Fixed: "the same channel" for two channels to one peer

Trying to rebalance between two channels to the same peer was refused as being
the same channel. It now says why it is not worth doing.

## [1.10.1] — 2026-12-11

Fixes from running a node: money between opening a channel and its
confirmations, and what can really come in over a channel. Only the
application image changes: no new setting, nothing to do after the update.

### Fixed: "Work it out" sent you to deposit money you already had

Opening a second channel right after the first, *Work it out* said the funds
were short and to deposit on-chain first. They were there: the change of the
first opening, waiting for its block. A channel opens only with confirmed
funds, and that is all the check looked at. It now shows the unconfirmed part
as a row of its own, and if that covers the gap it says to wait for the next
block instead of depositing. When money really is missing, the amount named is
what is still missing with the unconfirmed part counted in.

### Fixed: a channel being opened showed up in no balance

From the opening until it had enough confirmations to be usable, a channel's
money was in neither balance: no longer on-chain, not yet *Your side*. The
wallet and the overview now show it as *Channel opening*, from LND's own
figure for channels that are still pending.

### Fixed: what can come in over a channel

*On the far side* was shown as your inbound room, but your peers cannot send
their channel reserve, just as you cannot send yours. The wallet, each
channel's details and the channel overview now show what is actually
receivable next to the raw figure; *Back in via* when rebalancing shows what
that peer can actually send; and the invoice page says nobody can pay you when
the far side holds no more than the reserves.

The spendable figure on your side is now worked out per channel as well. A
channel a peer opened to you, with nothing on your side yet, used to make
*Of that, actually spendable* smaller by its reserve.

### Changed

- *Missed forwards* says what it cannot see: payments that already fail at
  your peer, for example for lack of balance on their side, never reach your
  node. An empty card does not mean enough can come in.
- The list of events in *What went through your node* shows a fee only for a
  forward that went through. A failed or still running forward earns nothing;
  the fee that was on offer stayed in the row and read like income. Earnings
  were never affected — they come from LND's list of completed forwards.

## [1.10.0] — 2026-12-06

The discount on the way back can now be set by hand for each channel, and it
stays as you set it. Only the application image changes: no new setting,
nothing to do after the update.

### Added: a fixed discount on the way back, per channel

A channel's row has a new choice, *Return-route discount*: *automatic by fill
level*, as before, or *fixed*, with the discount in ppm. A fixed discount is
set at once, even without a network measurement, as a negative inbound fee
with an inbound base fee of 0. It replaces one set outside the application.
The automation then leaves it alone, also when the switch is turned off, and
the fee panel's *Set fees* for that channel keeps it. A fixed 0 keeps the
channel free of any discount. Back on *automatic*, the automation takes the
fixed discount over as its own and keeps, changes or removes it like its own;
one changed outside the application in the meantime stays. If LND turns a
fixed discount down, the choice is not kept. A node older than LND 0.18 gets
a clear refusal instead.

### Changed

- The channel row shows the discount on the way back as a plain number, the
  way you enter it, instead of LND's negative value. It now has its own block
  under *Steering*, between the fee and the maximum per payment. A surcharge
  set outside the application is shown as one, and an inbound base fee is
  named.

### Fixed

- The input fields in a channel's *Steering* — rate, base fee, maximum per
  payment — were the browser's white boxes on the dark page. They now look
  like every other field.

## [1.9.0] — 2026-12-05

Solo mining against your own node. A NerdMiner or a Bitaxe on your home
network gets its work from your bitcoind and hands a found block back to it —
no pool, no fee. A new, optional service in the stack, switched on in the
interface. Take the new `docker-compose.yml` for it; see *Upgrading*.

### Added: solo mining under *Mining*

A new tab, *Mining*, under *Bitcoin*. One switch starts the mining service,
[public-pool](https://github.com/benjamin-wilson/public-pool), a Stratum
server built from a pinned commit of its source. It takes its block templates
from your node, hears about every new block over ZMQ, and submits a found block
to your node. The whole reward goes to the address set in the miner: the
developer fee stays off, and nothing is reported to anyone else's server.

- **What to type into the miner,** named exactly as the NerdMiner's setup
  page names its fields — *Pool url*, *Pool port*, *Pool password*, *Your BTC
  address* — each with a copy button, plus step-by-step help for a NerdMiner
  and a line for a Bitaxe and other Stratum miners. The NAS's address is the
  same one the Electrum card uses; enter it once, on either page.
- **What your miners are doing:** the devices, their hash rate per kind of
  device, the best share and the blocks found, refreshed while the tab is
  open.
- **The odds, honestly,** from your own node's difficulty: the chance per
  block and the years a block takes on average at this hash rate. For a
  NerdMiner that is a lottery ticket, not an income.

### Security

- **Its own RPC login, limited to four calls:** `getblocktemplate`,
  `getmininginfo`, `getrpcinfo` and `submitblock`. Over RPC it cannot read a
  wallet, send anything or change the node. Tested against a real Bitcoin
  Core: a block mined with exactly these four, every other call tried refused.
- **What the RPC limit does not cover:** like every service, it runs as your
  user on the shared data volume. A hole in public-pool or one of its packages
  would reach the other services' files — LND's included. That is why it
  stays off until you switch it on and answers on your home network only.
- **The Stratum port (3335) is on your home network only.** Stratum has no
  sign-in, so never forward it in your router; `MINING_BIND=127.0.0.1` closes
  it for the home network as well. Until you switch mining on, nothing answers
  on it.
- The service runs like the others: read-only root, no capabilities, as your
  user. The image is built from a pinned commit; the npm packages come with
  their checksums, and the native modules are built against Debian's
  libraries instead of downloading anything unchecked.
- **Tested end to end in CI:** the real image, with the configuration the
  application writes, against a real Bitcoin Core on regtest. A miner speaking
  Stratum like a NerdMiner finds a block, the block is in the chain, the whole
  reward is at the miner's address, new work on the new block arrives over ZMQ
  well before the one-minute refresh, and the page sees the device and the
  block.

### Licence

public-pool is GPL-3.0. The source of the pinned commit ships inside the image
`satcortex-pool` under `/usr/share/licenses/public-pool/`; the details are in
`THIRD-PARTY-LICENSES.md`. SatoshiCortex itself stays Apache-2.0.

### Upgrading

Take the new `docker-compose.yml`. It adds the service `pool` (image
`ghcr.io/ikarusmk/satcortex-pool`) and passes the mining port to `app`. Then:

```
docker compose pull
docker compose up -d
```

Nothing to add to the `.env` — the compose file carries the defaults. Three
lines in `example.env` show them, should you want other values:

```
MINING_VERSION=latest
MINING_BIND=0.0.0.0
MINING_PORT=3335
```

The new container starts and waits; nothing mines until you switch it on.
**The first time you switch mining on, bitcoind restarts once** to take the
mining service's login, and the first work for your miner comes with the next
block — on average ten minutes. LND keeps running and reconnects to bitcoind
by itself; channels stay open.

With the old compose file everything works as before, and the *Mining* tab
says the service is missing.

## [1.8.0] — 2026-12-04

Connecting to a node that is only reachable over Tor no longer gives up after
five seconds, a refusal by the other node says why, and every suggestion shows
the smallest channel that node has today. Only the application image changes:
no new setting, nothing to do after the update.

### Added: the smallest channel of every suggestion

How large does a channel have to be for a node to accept it? No node
announces its limit. The suggestions now show the smallest channel each node
has today, from your own graph — in the list, in the card of *My network*
and under *Look at the node*. It is a hint, not a promise. It appears after
the next daily measurement, or right away with *Measure now* under *Fees*.

### Added: a clear message when the peer refuses a channel

Until now a refusal read "Your node refused that" followed by Lightning's raw
text, although it was the other node that said no. The message now says the
peer refused the channel and why: too small, with its minimum in sat; too
large; too many new channels waiting on its side; its operator's own rules;
or an error on its side, such as not being in sync yet. Any other reason is
shown in the peer's own words. It also says that nothing was sent and your
balance is unchanged.

### Fixed: connecting to a node over Tor

*Connect* — and *Open a channel*, which connects first — gave up after five
seconds. Over Tor, building the line alone often takes longer, so a node that
can only be reached over Tor showed "Lightning is not answering right now. Is
the service running yet?" while Lightning was running fine. Opening a channel
to such a node even said the outcome was unclear and not to repeat it,
although nothing had been sent. Each attempt now gets half a minute (Lightning
is given the same limit), all addresses of a node together at most 45 seconds,
and the message says what happened: no connection to this node came about,
your Lightning is running — and when opening a channel, that nothing was sent
and your balance is unchanged, so trying again is fine.

### Fixed: small things under *Open a channel*

A long message next to a row of buttons, such as a refusal by the peer, no
longer squeezes the buttons onto two lines; it moves below them instead.
*Last announced* under *Look at the node* said "0 days ago" and now says today
or yesterday. The help below the buttons called *Look at the node* by another
name, and a time limit in a message could break between number and unit.

## [1.7.1] — 2026-12-04

My network and the suggestions for new channels in one place, and a picture
that is easier to read. Only the interface changes: no new setting, nothing
to do after the update.

### Changed: My network gets a tab of its own

*My network* moves out of *Channels* into its own tab on the left, under
*Lightning*, and the suggestions for new channels move with it, below the
picture — one place to look for whom to connect to next. The picture is drawn
anew: a ring around each peer shows how much of the channel's balance is on
your side, suggestions hang on arcs that bend towards the middle instead of
straight dashed lines, and a selected point comes forward together with
everything it is connected to while the rest fades. The figures appear in a
card beside the picture (below it on a phone); without a selection it shows
your own node in total. One switch now sorts the picture and the list
together. Every suggestion — in the card and in the list, which now carries
rank numbers — has *Open a channel …*, which switches to *Channels* and fills
in the form; nothing is opened before you confirm it.

### Changed: plainer names for the two roles in German

The German interface now says *Empfänger* and *Zahler* instead of *Senke* and
*Quelle*: a button reading *Senken* looked like the verb. English keeps sink
and source.

## [1.7.0] — 2026-12-04

Routing, part two: choosing peers by data. Everything comes from your own
node; nothing is asked of an outside service. Handling stays as it was — no
new switch to turn on.

### Added: suggestions for new channels

Once a day, in the same pass that measures the network fee median, the
application notes for every node how many nodes it would bring newly within
your reach, whether it looks like a sink or a source (an estimate from what
others charge to reach it against what it charges itself), and its size.
*Open & close* lists the candidates — at least 10 channels, a median of one
million sat per channel, 90 days of age — sortable by new routes, sinks,
sources or size. *Look at the node* now shows the same values for any pubkey.
If these values cannot be saved on a given day, the previous day's stay; the
fee measurement and the automation run regardless.

### Added: the fee automation anchors each channel to its peer

Instead of the network median for every channel, the automation uses what
other nodes charge to reach that channel's peer, once three of the last seven
measurement days back it. It stays between half and five times the network
anchor. Each channel row says which anchor applies.

### Added: My network

A picture of your node's neighbourhood near the top of *Channels*: your node
in the middle, your peers on the inner ring with the balance of their channels
drawn into the line, and the twelve best suggestions outside — joined by a
dashed line to the peers they already have a channel with. Tap a point for
its figures: balance, forwards and fees of the last 30 days, missed forwards,
and for a suggestion what it brings newly within reach. The daily graph
measurement now also notes which of your peers each node is connected to.

### Added: a discount on the way back for nearly empty channels

In step 4 the automation sets a negative inbound fee of half the anchor on
that channel, so payments coming in over it — which refill it — get cheaper.
It is removed again in the other steps, and when the channel leaves the
automation; if LND does not answer then, the next run removes it. The
automation only touches an inbound fee that is empty or its own: one set
outside the application stays, and that channel gets no discount. Nodes older
than LND 0.18 get everything else, without the discount.

### Added: missed forwards per channel

A new panel under *Earnings* counts, per outgoing channel and for 7, 30 or 60
days, the forwards that failed on your side because of too little balance,
your maximum per payment, or a channel that was not usable — with the amount
and the fee that was on offer. Probes are included, and the panel says so.

### Changed: LND v0.21.8-beta by default

New installs start on LND v0.21.8-beta instead of v0.21.3-beta. Since
v0.21.6, LND no longer opens Multipath TCP listeners; that closes the
demonstrated remote exploit of the Linux kernel flaw CVE-2026-98432 through
LND. LND's notes call it a mitigation: the patched kernel is the fix, and
they advise turning MPTCP off on the host as well. None of the releases in
between migrates the database.

Compared tag against tag: LND's REST routes and its macaroon permission
tables are unchanged, so the application needs nothing new. The one new
failure reason, `INVOICE_INTERCEPTOR_ERROR` — a program attached to invoice
processing reported an error — now has its plain-language text in *What went
through your node*.

A running node keeps the LND version in its own `.env`.

### Fixed: one rejected channel held up the fee automation

When LND rejected the new fees for one channel, the automation stopped there,
and every channel after it waited for the next day. It now carries on with the
others, keeps what it has done, and reports the rejection afterwards.

### Fixed: "announces no address" when it was not measured

The setup page said your node announced no address whenever Bitcoin Core had
not answered `getnetworkinfo` — for example while it restarted. It now says
the addresses cannot be queried right now.

## [1.6.2] — 2026-12-03

The remaining findings of the read-through of 1.6.0 on 2026-12-02. Handling
stays as it was: no new prompts, no new settings. One thing to do if you use
Sparrow with this node: enter its details once more, see below.

### Changed: Sparrow gets its own, limited access

The page for wallet software showed the application's own RPC credentials,
and they allow every call: stopping the node, discarding blocks, banning or
adding peers. The text next to them said the release only allowed querying
the chain and submitting transactions.

Wallet software now has a user of its own. Bitcoin Core lets it send exactly
the 22 calls Sparrow sends: query the chain, submit transactions, and keep
the watch-only wallet Sparrow creates inside the node, which holds no private
keys. The application and LND keep their full access.

The first start after the update gives the application new credentials,
because the old ones may still be stored in a Sparrow on your network. Bitcoin
Core restarts once for this. **If you use Sparrow with this node, copy the
user and password from *External wallets → Wallet software* into Sparrow once
more.**

### Fixed: a close without a final answer was reported as refused

When LND's close stream ended without naming the closing transaction, or the
connection broke after LND had accepted the close, the interface said the
close had failed. It may well be running. It now says "no final answer, do
not repeat it, check the channel list". An error from LND and a connection
that never reached LND are still reported as such.

### Fixed: digits that are not 0–9

Closing a channel, rebalancing, the PIN, the port of a tower address and a
network prefix accepted any character Python calls a digit, such as "²" or
Arabic-Indic digits. Some of these ended in an internal error, others were
read as a different number; a PIN could be set that no ordinary keyboard can
type. Only 0–9 is accepted now.

### Fixed: setup choices could overwrite each other

Two setup steps at the same moment could each save a copy of the setup
state that did not know the other's choice, and one choice was lost. Reading,
changing and saving the state now happen as one step.

### Fixed: sending

The fee estimate before sending took the speed only in exactly the spelling
of the interface; "Normal" was an internal error. Every spelling the
send itself accepts works now.

### Fixed: the yield of a young channel

The yield per month divided a channel's earnings by the whole period shown,
also for a channel that had existed for only part of it. A ten-day-old channel
showed a ninth of its real rate in the 90-day view. It is divided by the
channel's age now, if that is shorter.

### Fixed: the services' configuration file

It was written in full and only then narrowed to 0640; for that moment it
was as readable as the process's umask allowed. It now goes through the same
private write as every other secret file: created with its final permissions
before anything is written.

### Fixed: mempool statistics

- A restart of Bitcoin Core counted as a gap in its message stream. Core
  numbers its messages per process, starting at 0, so the first message after
  a restart is not a gap. A gap after the restart is still counted.
- A reorg was only counted. The transactions of the disconnected block kept
  its height and were never recorded as confirmed again. The block is now
  taken back, and the next block that contains them records them anew.

### Changed: CI

- hadolint and dclint ran as `latest`, so a third-party image that can
  change under the same name decided between green and red. Both are now
  pinned by version and digest, in `check.yml` and in `tools/pruefen.sh`, and
  Renovate keeps both places current.
- The release gate in `images.yml` did not fetch Bitcoin Core, so the tests
  against a real node were skipped there. It now runs the same step as
  `check.yml`; a test keeps the two identical.

## [1.6.1] — 2026-12-03

Fixes from a full read-through of 1.6.0 on 2026-12-02. Handling stays as it
was: no new prompts, no new settings.

### Fixed: one large request could take the application down

The application read the whole body of a request before checking anything,
even before the sign-in. A single 100 MB request from any device in the home
network drove it from 84 to 588 MB, above the container's limit. Bodies are
now limited before they are read: 64 kB for ordinary requests, 5 MB for
uploading a channel backup, and only with a valid session.

### Fixed: a payment without a result was reported as failed

When LND's payment stream ended without a final result — LND restarting, a
broken connection — the interface said "payment failed", although the payment
could still be on its way. Paying an invoice and rebalancing now say "no
result yet, do not repeat it" in that case. Rebalancing again would have paid
a second, fresh invoice.

### Fixed: deleting the wallet while LND was only slow

Deleting the wallet waits for LND to stop before it removes the files. A
timeout counted as "stopped". Now only a refused connection, seen twice,
counts.

### Fixed: fee automation never invents values

- If neither the fee report nor the channel's own policy could be read, the
  automation set its rate anyway and filled base fee and time lock with 0 and
  144. It now leaves such a channel alone and says why.
- A fee you set by hand could be overwritten by the automation running at the
  same moment. Both now take turns.

### Fixed: Electrum

- If Bitcoin Core did not answer when the service first read the accounts,
  wallets were shown an empty account with a balance of zero. They now get an
  error instead.
- A search for an account's history that was interrupted counted as
  complete, and registering the account again did nothing. It is searched
  again now, and an interrupted search is shown as such after a restart.

### Fixed: a double click could pay twice

Only sending and opening a channel refused a second, simultaneous request.
Paying an invoice, rebalancing, closing a channel and raising the fee of a
transaction do now too.

### Changed: outgoing requests no longer name the software

Prices, news and the update check sent `User-Agent: satcortex`, over Tor too,
which marked the requests as coming from a SatoshiCortex node. They now send
the Tor Browser's user agent. Every built-in source that accepted the old one
accepts it too (measured on 2026-12-03); without any user agent, 15 news
sources refused. Requests through Tor's HTTP tunnel also get a separate
circuit per destination, so exchanges, news sites and GitHub no longer see
the same exit at the same moment.

### Fixed: image builds

- Images built outside a release (the weekly Tor rebuild, a manual start)
  were called `dev`, because the build could not see the release tags.
- A manual start without a version would have moved `latest` to untested code
  from `main`. Our own images are now always built from the release they are
  named after, and a manual start never moves `latest`.
- Two builds for the same branch or tag no longer run at the same time.

## [1.6.0] — 2026-11-16

A security release after a full review of the application on 2026-11-15
(details in [SECURITY.md](SECURITY.md#audit-of-2026-11-15--the-application)).
Handling stays as it was: no new prompts in front of settings.

### Fixed: a session could write its own lines into bitcoin.conf and lnd.conf

The node name and the announced addresses were checked for line breaks, but
not for the Unicode line separators U+2028, U+2029 and U+0085. The next
rewrite of the file turned them into real lines — enough to switch off LND's
macaroons or to have Bitcoin Core run a command at startup. A signed-in
session was all it took. Every such value must now be printable, addresses are
written in their parsed form, and the files are never written with a line
separator other than a plain newline.

### Changed: without a PIN, money moves only with the account password

The PIN stays optional. Without one, the field in front of sending, opening
and closing channels, paying, rebalancing, deleting the wallet and issuing or
revoking wallet keys now asks for your account password. With a PIN, nothing
changes. Wrong tries count per session, so a stolen session cannot lock you
out any more.

### New: the interface over HTTPS on port 3334

The interface also answers over HTTPS, with a certificate the node makes for
itself. Your reverse proxy keeps using 3333, which is unchanged. A calm,
closable hint points to the encrypted port when you open the interface over
plain HTTP from another machine, with the fingerprint to compare.

### Fixed: the Electrum service under load

One small request could make a 32 MB answer, and a few connections drove the
application out of memory. Answers per request are bounded now, the load on
Bitcoin Core is rate-limited, connections are counted from the start, and the
service keeps accepting after running out of file handles. Real wallets stay
far below the limits.

### Fixed: sign-in

- The emergency door (password sign-in next to an identity provider) now stays
  shut when in doubt: any forwarding header, a caller from the host itself or
  the container network, or the provider's public host name close it. Open it
  by IP address from your home network.
- Eight wrong passwords from any device no longer lock you out — the counter
  is per device.
- Writing calls from other sites are refused by the browser's own
  `Sec-Fetch-Site`; this works unchanged behind a reverse proxy.
- The API description (`/api/doku`, `/redoc`, `/openapi.json`) needs a sign-in.

### Fixed: smaller things

- Secret files (passwords, PIN, sessions) are created with mode 0600 from the
  first byte instead of being tightened afterwards.
- The channel-backup target accepts only `http(s)` addresses outside this
  device, and fetching it follows redirects only on the same host.
- Peers and watchtowers on internal addresses are refused before dialling.
- `time_lock_delta` cannot be set below 40 any more (LND's minimum is 18).
- Sending or opening a channel twice at once runs only once.
- The log no longer claims the application's macaroon lacks `onchain:write`.
- News feeds in encodings other than UTF-8 and Latin are refused.
- Renovate no longer merges GitHub Actions updates on its own, and every
  update waits seven days before it is proposed.
- Several malformed inputs (a NUL byte in a path, an invalid channel point,
  deeply nested JSON on the Electrum port) answer with an error instead of
  failing inside.

### Upgrading

Only the application image is new; Bitcoin Core, LND and Tor keep running,
and the wallet stays unlocked.

- For HTTPS, take the new `docker-compose.yml` (it adds the line for port
  3334). With the old one everything works as before, just without HTTPS.
- Optional: `WEBUI_TLS_NAMES=<your NAS IP or name>` in the `.env`, so the
  browser accepts the name as well as the certificate.
- No PIN set up? From now on the money paths ask for your account password.
- If you use the emergency door by your domain name from home, use the IP
  address instead.

## [1.5.1] — 2026-10-17

### Fixed: the update check compares the LND version that actually runs

*Settings → Updates* kept offering a newer LND although it was already
running. The check never asked LND: it always compared the version this
project ships (0.21.3), so raising `LND_VERSION` in the `.env` changed
nothing. It now reads the version from LND itself and remembers it, so a
locked wallet — where LND answers no such question — does not bring the old
number back. Before LND has started for the first time, the shipped version is
compared as before, and the page says so.

### Changed: a new version is announced once its image is ready

The feed a release comes from names it as soon as its tag exists — for LND
0.21.4 a day before the signed files, and our image is built only after those.
*Settings → Updates* now asks the registry over Tor whether the image is there
and offers the `.env` line only then. Until it is, the page says the version
has been released and its image is still being built. If the registry cannot
be reached, the version is still named, with a note on what a
`manifest unknown` would mean.

### Fixed: a test that failed now and then on a busy CI machine

The check that no background thread outlives shutdown also caught a helper
thread of the test server that AnyIO stops without waiting for it. Those get a
moment to finish now; anything that really hangs is still reported.

### Upgrading

Only the application image is new; Bitcoin Core, LND and Tor keep running.
Nothing to change in `docker-compose.yml` or `.env`.

## [1.5.0] — 2026-10-01

### Added: fees per channel by fill level

- The fee automation now prices **each channel by how full it is on your
  side**: from 80 % half the anchor, 50–80 % the anchor, 20–50 % one and a
  half times, below 20 % three times. The anchor is the network median within
  the four-week band, as before.
- It decides on the **average** fill level, never on the moment. Every channel
  is measured hourly; the automation looks at the last 24 hours — or 72, if
  you choose *every three days* — and touches a channel at most once in that
  period. A channel without enough measurements (right after the update, or a
  new one) waits until at least half the period is measured, and its row says
  so. Five percentage points of slack at each step boundary.
- One switch for all channels, and a choice per channel: *automatic* or
  *fixed*. A fixed channel is never touched, the base fee never.
- It **never moves money**. Rebalancing stays a button you press, with your
  PIN.

### Added: a maximum per payment for each channel

The largest single payment a channel forwards (`max_htlc`), set in the
channel's row: fixed by hand, or following the fill level — half of what is
spendable on your side, rounded down to 10,000 sat, never below 1 % of the
capacity. Checked against what LND accepts for that channel before anything
is sent.

### Added: earnings per channel

Fees earned against what the channel cost to open, rebalance and close — per
7, 30 or 90 days or since the start, with a monthly chart, a table per channel,
the earnings per million sat of capacity, and the final balance of closed
channels. The fee counts at the outgoing channel, rebalancing at the channel
that was refilled, opening only if you opened it. Fees of outside swap
services never reach LND and are not included; the page says so.

### Changed: the Channels page

- An overview on top — capacity, your side, the far side, the net of the last
  30 days — with buttons to open, rebalance, fees and earnings.
- One row per channel with bar, capacity, fee and automation step, maximum per
  payment, reachability and the net of 30 days. A row unfolds into the
  channel's balance, age, who opened it, the steering of fee and maximum, its
  earnings since opening, and the buttons for exactly this channel.
- The panels below sit in sections: *Earnings*, *Steer*, *Open & close*,
  *Watch*, *Protection*.
- The *Forwarded* summary is part of the earnings now. *Your node in the
  network* moved to the *Node* tab.

### Changed: every table fits a phone

On a narrow screen each table — what went through your node, earnings, route
knowledge, blocks, the countries on the map — turns into stacked rows with the
column names beside the values. No view scrolls sideways at phone width.

### Changed: housekeeping

Comments and test descriptions describe reports from operation in their own
words instead of quoting them, and every example address in the code and the
tests comes from the documentation ranges.

### Upgrading

Only the application image is new; Bitcoin Core, LND and Tor keep running.
Nothing to change in `docker-compose.yml` or `.env`.

If the fee automation was switched on, it now steers each channel by its fill
level and sets a maximum per payment that follows it — starting once about
half a day of fill levels has been measured. Channels you want to keep as they
are: open their row and choose *fixed*.

## [1.4.2] — 2026-09-29

### Changed: the wallet keeps on-chain and Lightning apart

- The balance comes in two blocks, *On-chain* and *Lightning · in your
  channels*, each with the two buttons that belong to it — *Deposit* and
  *Send*, *Create invoice* and *Pay invoice*. They jump to the matching panel
  further down.
- Your transactions stay right under the balance. Below them the panels sit
  in two sections, *On-chain* (`bc1…`) and *Lightning* (`lnbc…`), each with a
  sentence on what belongs there.
- *Receive* is now called *Create a Lightning invoice*. Next to *Pay a
  Lightning invoice* it did not say which of the two ways it meant.
- The note on the channel reserve sits under both blocks instead of as a
  narrow column beside the numbers.

### Changed: "What went through your node", second pass

Found on a running node after 1.4.1.

- Your own rebalancing is shown as *Rebalancing* — out via one channel, back
  via the other — instead of as a payment from you and one to you. It is
  recognised from LND's own payment list: a payment that comes back over one
  of your own channels. A failed attempt no longer reads like someone else's
  payment gone wrong, and it gets no warning colour — nothing was lost.
- The list of events has its own heading. After a single refusal it ran
  straight on below the table of reasons and read like a second header row.
- A payment stands once, not as *started* and again as *went through*. The
  amount moves into the line with the outcome — also for lines recorded
  before this version.

### Upgrading

Only the application image is new; Bitcoin Core, LND and Tor keep running.
Nothing to change in `docker-compose.yml` or `.env`.

## [1.4.1] — 2026-09-29

### Fixed: the Electrum card gives each app the line it accepts

Found at the first test with a real device.

- The card offered `host:port`, and Trezor Suite answers that with *Invalid
  URL* — it wants `host:port:t`. Each route now shows one line per app, ready
  to copy: Trezor Suite with `:t`, the BitBoxApp without; an IPv6 address in
  brackets.
- The home network address came from the browser's address bar. Opened
  through a domain behind a reverse proxy, that was the domain — useless for
  Electrum. The card now takes an IP address or a home-network name from the
  address bar, and otherwise asks for the server's address once and keeps it.
- The steps in the interface name the apps' real menus — checked against
  Trezor Suite 26.9.2 and the BitBoxApp's source — in German and English, and
  say that a BitBoxApp account can hold a Native SegWit and a Taproot key.

### Fixed: an earlier "in use since" date searches again

Registering an account again with an earlier date now makes the node search
from that date. Before, a second registration only loaded the wallet, and
history older than the first date stayed missing. Checked against a real
Bitcoin Core with the chain's clock moved ten days forward.

### Changed: "What went through your node" says what it means

- Forwarded, to you and from you are shown apart. LND says it in the channel
  numbers: no incoming channel for a payment you send, no outgoing one for a
  payment to you. So "channel 0" is gone — also for entries recorded before
  this version.
- Every reason LND knows, all 53, in plain language. A warning colour and a
  concrete step only where there is something to do: a channel out of
  balance on your side, an amount above your channel maximum, a peer that is
  not connected.
- Probes — payments without an invoice that others send to test a route to
  you — are counted on their own. They are not a fault; nothing to do.
- Both lists are tables now, like the routes your node has learned: what was
  turned down (direction, reason, route, count) and the latest events (time,
  direction, result, amount, fee, route). Channels by name; a forward that
  went through shows the fee you earned.
- Where LND's detailed reason says "no detail", the reason on the wire is
  shown instead of nothing.

### Added: look up and copy every connection

Each line under *Your connections* now has *Look at the node* and *Copy key*.
Nodes without a name showed only a shortened key before — neither to look up
nor to copy.

### Fixed: copy buttons never stay silent

Where the clipboard asks for permission and never answers, every copy button
on the page stayed silent. After a second and a half the text is now marked
and the button says so. Lists that refresh on their own — the Electrum routes
while an account is searching, *Your connections* — are only rebuilt when
something changed, so the *Copied* note stays.

### Upgrading

Only the application image is new; Bitcoin Core, LND and Tor keep running.
Nothing to change in `docker-compose.yml` or `.env`.

## [1.4.0] — 2026-09-28

### Added: BitBoxApp and Trezor Suite over Electrum — without electrs

Both apps connect only to an Electrum server. SatoshiCortex now answers the
Electrum protocol itself, under *External wallets* — no extra container, no
address index over the whole chain, no hours of extra syncing.

You register an account with its **public** key (xpub, ypub or zpub; for a
plain xpub you pick the address type). Bitcoin Core follows it as a watch-only
wallet and searches the chain with the block filters the node builds anyway.
Everything else the apps ask — headers, transactions, merkle proofs, fee
estimates, broadcasting — comes from Bitcoin Core directly. Signing stays on
the device; the service only passes on what the device has already signed.

- **Two routes:** your home network (opt-in, see *Upgrading*) and Tor, with an
  onion address of its own while the service is switched on.
- **TLS and plain TCP on the same port**, told apart by the first byte. The
  tab shows the self-signed certificate and its fingerprint for the BitBoxApp.
- **One search at a time.** Registering several accounts queues them; each
  waits for the one before, so the node is never searching twice at once. An
  account whose search had not yet started when the application restarted
  says so and asks to be registered again — and does not hold up the others.
- **Private keys are refused** before they go anywhere. The public key is kept
  only in the node, never in the application's settings.
- **Protocol 1.4**, the version both apps pin and electrs speaks. A daily
  check reads both apps' sources and fails the moment either asks for a
  command or version this service does not answer.
- Tested end to end against a real Bitcoin Core on regtest: the command
  sequences of both apps, balances, unspent outputs and history against what a
  wallet holding the keys reports itself, every header linking to the tip and
  every merkle proof leading to the header's root, and a payment signed by the
  "device" and broadcast through this service. These tests now run in CI with
  the same verified Bitcoin Core release as the image.

### Upgrading

Tor works without any change. For the **home network** route, take the new
`docker-compose.yml` (it adds one port line to `app`, closed by default) and
set both lines in your `.env`:

```
ELECTRUM_BIND=0.0.0.0
ELECTRUM_LAN_PORT=50001
```

Never forward that port in your router.

## [1.3.3] — 2026-09-27

### Fixed: *Look at the node* called a node reachable without checking

When a node showed no warnings, *Look at the node* said it "announces
regularly, is reachable and well connected". The reachable part was never
checked. Every finding in that box comes from your own graph — what the node
announces about itself — and announcing an address does not mean anything
answers there. The channel list could show a partner as rarely online while
the lookup called it reachable in the same moment.

The verdict now says only what the graph can tell: announces regularly, lists
an address, is well connected — and that this says nothing about whether the
node answers right now. Below it, a second line reports what your node
actually knows at this moment, from LND and without any new measurement:

- **Connected right now** — your node has a live connection to it.
- **Not connected, even though you share a channel** — LND re-establishes
  connections to channel partners on its own; if none is up, the node cannot
  be reached at the moment, and nothing flows through that channel.
- **No connection, no channel** — normal; *Connect* shows whether it answers.

If LND cannot tell, the line is left out rather than guessed. A node that is
not in your graph can still show as connected, for example one with only
private channels.

### Upgrading

Nothing to change in `docker-compose.yml` or `.env`. Pull the new image and
redeploy.

## [1.3.2] — 2026-09-26

### Fixed: "your node appears NOWHERE in the Lightning graph" — on every node

Under *Wallet*, every running node read: "as long as you have no public
channel, your node appears NOWHERE in the Lightning graph". It said so on nodes
with public channels too — the sentence depended on the wallet state only,
never on the channels. Found while renewing the screenshots.

The interface now works it out from your own channels. A public channel is
announced from its sixth confirmation on (BOLT 7), and the node with it; the
block it was funded in sits in the channel's short channel id, so no extra
call is needed. The line now says one of three things: your node is in the
graph, your public channel will be announced from its sixth confirmation on,
or — only when there really is no public channel — that nobody finds it yet.
Until the channels have loaded, it claims nothing about the graph at all.

### Changed: the README shows the current version

All screenshots are new. The earlier ones dated from before the first public
release — an old version number, the navigation without *Connect*, and a
display fault fixed in 1.2.5. New screens show the network contribution, the
mempool tiles, the blocks, the fee panel and receiving over Lightning. The
highlights now name what had been missing: paying and receiving, moving
liquidity, fees against the network, the channel backup to your own WebDAV,
restoring, and how the wallet opens after a restart.

### Upgrading

Nothing to change in `docker-compose.yml` or `.env`. Pull the new image and
redeploy.

## [1.3.1] — 2026-09-26

### Fixed: "database is locked" and lost messages in the evaluation

Seen on a running node: `sqlite3.OperationalError: database is locked`, and
shortly after a gap in bitcoind's event stream.
Both had the same root in the part that records what bitcoind reports.

- **It asked the node about its sync state for every single message** —
  through the full status query, five RPC calls, two of which wait for
  Bitcoin Core's main lock. With a busy mempool that is dozens of messages a
  second, and during a new block each of those calls can hang for up to
  fifteen seconds. It now asks once every thirty seconds, with one call.
- **It held the database's write lock while it waited.** Rows of the last
  seconds were written but not yet committed when those calls started, so
  every other writer — the HTLC stream, the news, the interface — waited
  twenty seconds and gave up. Events are now collected in memory and written
  in one short transaction that contains database work and nothing else.
- **No answer was taken for "back in sync".** When that status call timed
  out, the recorder put its connection down and reconnected — and everything
  published in between was lost. Only a clear "yes" from bitcoind pauses it
  now.
- **A locked database no longer kills the recorder.** Before, the error
  ended its thread, and the evaluation stood still until the application was
  restarted. Now the collected events wait and are written on the next
  attempt, with the time they arrived. Should the database stay unwritable
  for a long time, what has to be dropped is recorded as a gap instead of
  missing silently.
- **Two more ways to the same error are closed.** SQLite starts a
  transaction as a reader; one that read and then wrote — every block does —
  failed at once if anyone else had saved something in between, however long
  it was willing to wait. Transactions now take the write lock at their
  start. And a failed write no longer leaves its transaction open.
- **The daily clean-up deletes in portions**, so it no longer holds the lock
  for as long as removing a whole day of transactions takes.

### Fixed: the fee fields showed a default instead of your fees

After every restart or reload the fee fields read 100 ppm and 0, whatever
the channels actually charged. The fees themselves were never lost — LND
keeps them — the interface just never asked.

- The fields are now filled with what the selected channel charges, taken
  from LND's fee report (`FeeReport`, checked in v0.21.3-beta), and a line
  below the channel choice says it in words. For *All channels* with
  different fees per channel, the line names the range and the most common
  value is filled in.
- The channel view refreshes itself regularly. What you type is not
  overwritten by that refresh; choosing another channel or setting the fees
  shows the current state again.
- If LND cannot say what the channels charge, the line says so instead of
  letting the default pass for your setting.

### Changed: the README's diagram shows the phone

*How it works* now draws both routes for Zeus — over Tor, through an onion
address of its own, and over your router's VPN — and says which ports open
only when you switch them on.

### Upgrading

Nothing to change in `docker-compose.yml` or `.env`. Pull the new image and
redeploy.

## [1.3.0] — 2026-09-26

### New: external wallets — Zeus on your phone, over Tor or VPN

A new tab, **External wallets**, connects Zeus on a phone to this node. Zeus
then talks to LND directly — balances, channels, invoices, payments —
depending on what you allow the device.

- **Two routes, and only these two.**
  - **Tor:** for the first Tor device the node creates an onion address of its
    own, for Zeus only. It is announced nowhere and exists only while at least
    one device uses it.
  - **VPN:** LND's REST interface on your home network, reached through your
    router's VPN. Off by default: set `LND_REST_BIND` and `LND_REST_LAN_PORT`
    in the `.env` and redeploy with the new `docker-compose.yml`. Nothing is
    opened to the internet.
- **Permission levels**, checked against LND's permission table
  (v0.21.3-beta): *view*, *receive*, *pay over Lightning* (no on-chain
  sending, no opening or closing channels — both need `onchain:write`) and
  *full*. Not even *full* may issue keys, so a stolen phone cannot mint itself
  a replacement that survives its revocation.
- **One root key per device.** Revoking a device deletes its root key: that
  device's key is worthless at once, every other key keeps working. The
  default root key, which the application's own macaroon hangs on, can never
  be touched.
- **Behind the PIN**, like every other way money can leave: issuing and
  revoking keys. The key is shown once, as a QR code and as text, and stored
  nowhere.
- **Said plainly in the interface:** LND has no spending limit for keys, this
  page's PIN does not apply inside Zeus, and a key cannot be tied to one of
  the two routes — LND hands every REST request to gRPC over `127.0.0.1`, so
  an IP lock would always see the same address.
- **QR codes up to version 20** (666 bytes). A key for Zeus is about 450
  characters long and did not fit into the previous limit of 213.

### Changed: the wallet-software release moved

The release for Sparrow and hardware wallets now sits in the same tab. Saving
it changes only the home-network release; before, it sent all network
settings along, taken from the fields of the settings page.

### Changed: build metadata

Images are built without BuildKit provenance, and no build record or build
summary is uploaded any more. Provenance stays verifiable through the signed
attestation:

```
gh attestation verify oci://ghcr.io/ikarusmk/satcortex:1.3.0 --owner IkarusMK
```

### Upgrading

- For the Tor route, pulling the new image is enough.
- For the VPN route, take over the new `docker-compose.yml` and add the two
  lines to your `.env` (see `example.env`). Without them nothing changes.

## [1.2.6] — 2026-09-24

### Improved: rebalancing knows the peer's limit and follows up by itself

A rebalance through a channel to an LDK node, for more than a quarter of that
channel's capacity, could never succeed: LDK accepts at most 25 % of a channel
in flight at a time. LND split the payment, the second part never left, and
after 80 seconds the interface said "no answer" and locked the button until the
page was reloaded. How it ended was only in LND's log.

- **The limit is shown before you press.** LND reports per channel how much
  the peer accepts at once (`local_constraints.max_pending_amt_msat` —
  checked in v0.21.3-beta: that is where the peer's `max_htlc_value_in_flight`
  ends up, and LND checks our own HTLCs against it). The rebalance box names
  it and the largest amount that fits into one round including fees, and
  nothing is sent that is bound to fail. The server checks the same, after
  the PIN.
- **No answer no longer means "reload and guess".** The server passes on the
  payment's identifier; the interface then follows the payment itself
  (`TrackPaymentV2`) and reports "moved" or "not moved" with the reason. The
  button stays locked while the payment is still in flight and unlocks as soon
  as the outcome is known.

### Fixed: test data and comments taken from a real node

Some test fixtures and comments used values from a real installation — an
address, amounts, identifiers — instead of made-up ones. They are replaced with
synthetic values (addresses from the documentation range 203.0.113.0/24).

## [1.2.5] — 2026-09-24

### Fixed: "Lightning can be set up" on a node that is set up

The *Lightning* box on the overview, and the header under *Wallet*, said
"Blockchain: complete — Lightning can be set up" as long as the chain was
complete, even with the wallet created, unlocked and channels open. The line
knew only the chain, never the wallet — the same kind of mistake that was
fixed in the hint below it on 2026-09-09.

It now says "can be set up" only while there is demonstrably nothing set up:
LND reports no wallet, or Lightning has not been configured at all. If LND does
not answer, nobody here knows whether a wallet exists, and the line just says
"complete". Both boxes share one function now, and a test runs it in Node
against every wallet state.

## [1.2.4] — 2026-09-24

### Fixed: the channel backup always reported "behind"

With channels open, the *Channel backup* box always said the stored copy was
behind — "your node has 2 channels, an older state was stored last" — even
though the backup had just been uploaded.

The app decided "has anything changed?" by a checksum of the encrypted backup.
LND encrypts every export with a fresh random nonce (`lnencrypt/crypto.go`,
v0.21.3-beta), so the same channels produce a different file each time. The
checksum never matched: the box reported a backlog that did not exist, and the
background job uploaded the backup again on every round, every few minutes. The
test double had always returned the same bytes, which hid it.

What counts now is **which channels** the backup covers: LND lists their
channel points in plain text next to the encrypted file. The backup goes out
when that set changes, and at least once a day regardless, since the channel
list does not cover everything else in the file. A failed upload no longer
overwrites the time of the last good one, and a first attempt that fails now
reads "never backed up" instead of "behind". The test double now encrypts
every export differently, like LND.

## [1.2.3] — 2026-09-24

### Fixed: no PIN field when opening a channel

With a transaction PIN set up, **Lightning → Channels** asked for it but showed
no field to type it into: "That needs your PIN." and nowhere to enter it.

The PIN field only appears once the interface has asked the server whether a
PIN exists. The Wallet, Setup and Settings views asked; the Channels view never
did. Anyone who went there straight after signing in could not open, close or
rebalance a channel. Visiting one of the other views first made the field
appear, which is why it went unnoticed.

The Channels view now asks as well. And when the server answers "PIN needed",
the interface re-reads the PIN state, so the field appears even if the PIN was
set up in another tab. A test now derives the list from the page itself: every
view that contains a PIN field must ask, not just the ones someone remembered.

### Fixed: "Raise the fee" under every unconfirmed transfer

The wallet offered **Raise the fee** under every outgoing transfer without a
confirmation — seconds after sending, and even when the fee was already enough.
The button raises the package to the "fast" rate; if the transfer already pays
that, it only costs money without speeding anything up.

Whether a transfer is stuck now comes from your own node's mempool
(`getmempoolentry`, Bitcoin Core 31.1). Two conditions, both required:

- at least one block has come since it entered the mempool, and it was not in it;
- its package (the chunk, so an earlier bump counts) pays less than your node
  currently estimates for the fastest option — the same rate the button uses.

Every waiting transfer now says where it stands, with the numbers: just sent,
fee is enough, stuck, not in your node's mempool, or no fee estimate. The button
appears only when it is stuck, or when Bitcoin Core is not answering and it
cannot be told.

### Fixed: a new channel only showed up in the wallet

After opening a channel, **Lightning → Channels** did not list it — only the
funding transaction appeared under the wallet's movements. LND's channel list
(`/v1/channels`) holds open channels only; a channel stays pending until the
peer has seen enough confirmations, and how many is the peer's choice (LDK
waits for six by default). Closing had the same gap in reverse: the channel
left the list while its balance was not back in the wallet yet.

The Channels view now also reads LND's pending channels (`/v1/channels/pending`,
fields checked against `lightning.swagger.json` of v0.21.3-beta) and shows each
one with what is still missing: confirmations until an opening channel is
active, confirmations until a close is final, blocks until a force-close
releases its funds. Pending channels get a neutral ring instead of the red dot,
which means "inactive, needs attention". They are not offered for closing or
rebalancing, since neither works before a channel is open.

## [1.2.2] — 2026-09-23

### Added: signed build provenance for every image

Until now, whoever pulled `ghcr.io/ikarusmk/satcortex` had to trust that it was
built from this repository — there was no way to check. That sat oddly with a
project that verifies the signatures of Bitcoin Core and LND before using them.

Every image built from a release now carries a signed SLSA build provenance
("built by this workflow, from this commit"), created with `actions/attest`
v4.2.2 and signed through Sigstore — no long-lived key to manage or leak. It is
stored next to the image in the registry:

```sh
gh attestation verify oci://ghcr.io/ikarusmk/satcortex:<version> --owner IkarusMK
```

What is attested is the image **digest**, not a tag — a tag can move, a digest
cannot. Only the job that pushes images may mint the signing token. Storage
records are left off: GitHub offers them only for organization-owned
repositories, and asking for one would mean granting a permission that
achieves nothing here.

Three new tests guard it: the provenance step exists, follows the build and
attests its digest; no other job may mint a signing token; and every
third-party action in both workflows is pinned to a full commit hash. The
pinning came in with the audit of 2026-09-22, but nothing checked it until
now. Each test was shown to fail against a deliberately broken workflow first.

### Fixed: fetching the mempool tiles took five clicks

Reported from operation: "Fetch tiles" under *Mempool* needed five clicks on
average before anything appeared, and each failure said "Could not be saved".

With 83,000 waiting transactions and an app container capped at one CPU, the
fetch took longer than the 25 seconds the browser waited — the server allows
Bitcoin Core 45 seconds of silence in the stream. The browser gave up, the
server kept working, and every new click started a **second** full fetch next
to the first, so they slowed each other down. Only when one finished and
cached its result for 20 seconds did a click land in that window and "work".

- The server now runs **one** fetch at a time; a second request waits for the
  running one and gets its result.
- The browser waits two minutes for this one call, not 25 seconds. A test
  keeps that at least twice the server's limit, like the one for payments.
- If it still takes too long, the message says so — instead of claiming that
  something could not be saved.

### Fixed: the generic error message claimed that saving had failed

"Could not be saved" was the fallback text for every error without a message
of its own — used in 36 places, almost all of them fetching, measuring or
withdrawing, where nothing is saved. It was patched in one place on
2026-09-13, but the text itself stayed. It now reads "That did not work."

### Changed: commit messages are English

Commit messages, tags and release notes are English from now on, like the rest
of the public-facing project. `AGENTS.md` fixed the language of the source and
of the documentation, but said nothing about commits, and they followed the
German of the source. The GitHub releases for 1.0.0 to 1.2.1 were created on
2026-09-23 from this changelog.

## [1.2.1] — 2026-09-23

### Fixed: the update box offered an old version — and a line that pins you to it

Reported from operation: the box under *Settings* offered **1.0.3** while
**1.2.0** had been out for hours. Three faults added up.

**It recommended the newest version of your own branch, not the newest.** For
Bitcoin Core and LND that is right: older branches are maintained there, and a
maintenance release in your branch is the safer step. SatoshiCortex has no such
branches — 1.0.3 and 1.0.4 are simply older steps on the way to 1.2.0, nothing
is carried back to them. A node on 1.0.2 was told "1.0.4, a maintenance
release, safe to apply", with 1.2.0 pushed into an "also available" below.
Core and LND keep their branch logic; only SatoshiCortex now always names the
newest.

**It handed out a line that pins you.** Under the number stood
`SATCORTEX_VERSION=1.0.x` to copy into the `.env`. Whoever follows `latest` —
the default — and copies it is pinned from then on and never gets another
update. The box now knows which tag the installation follows (the compose file
passes it on as `SATCORTEX_ABBILD_TAG`): with `latest` it says "pull again" and
shows no number to copy; with a fixed number it shows the line; if it cannot
know, it names both ways. The explanation below it was also the one for Core
and LND, including "docker compose build lnd" — SatoshiCortex now has its own.

**Its answer was up to a day old and did not say so.** "Once a day is enough"
was written for two projects that release a few times a year. SatoshiCortex had
four releases in nineteen hours. It is now checked every six hours, and the box
shows when it last looked.

### Fixed: an older tag pushed again would have moved `latest` backwards

The image workflow claimed to set `latest` "only when it really is the newest".
Only the manual start was guarded. A tag push set `latest` every time — also for
an older tag that was merely moved or rebuilt. Every installation following
`latest` would have been downgraded on its next pull, silently; that concerned
every image in such a run, Tor included. On a tag push, `latest` now goes only
to the highest release tag, and if the list of tags cannot be read the build
fails loudly instead of quietly leaving `latest` where it was.

The tests for it do not read the workflow text — they **execute** the real step
from the YAML file, in the same shell GitHub uses, against a stand-in `gh`.
Against the old workflow they fail; against the new one they pass.

## [1.2.0] — 2026-09-23

The last of the three gaps from that measurement. LND has a second invoice
interface, `invoicesrpc`, with six REST routes — and we used **none** of them.
Invoices were issued through `/v1/invoices` and the answer to "has it been
paid?" came from reloading the list of the last twenty.

That answers the wrong question. Someone holding out a QR code does not want
to know whether one of their last twenty invoices is paid. They want to know
whether **this one** just was, at the moment it happens.

### Added: the invoice tells you itself when it is paid

After you create an invoice, the panel now waits on it. The server attaches to
LND's `SubscribeSingleInvoice`; LND reports by itself the moment anything
changes, and the line under the QR code turns into "Paid. 1,500 sat arrived."
No polling, no switching views and back.

The request deliberately stands still for up to 45 seconds and then returns
with the state as it is — an expired deadline here is the normal case, not a
fault, and the interface does not flash an error every round. A torn
connection does not end the wait either: it pauses five seconds and reattaches,
because a single twitch in the network must not make a live panel look dead.

### Added: look up a single invoice

`LookupInvoiceV2`, for the invoice that has already dropped out of the list of
the last twenty.

### Added: withdraw an invoice

`CancelInvoice`, on the freshly created one and on every open one in the list.
A mistyped amount, a wrong purpose, or a deal that fell through — an invoice
otherwise stays payable until it expires, including by someone who still has
the QR code on screen.

No PIN, for the same reason as issuing one: it moves no money, it withdraws a
claim. But **only while the invoice is open**. One that is already holding the
payer's money is left alone — cancelling that would hand the money back, which
is how a hold invoice is meant to work and not a decision anyone should make in
passing.

### Not built, on purpose

Three of the six routes stay out, and the reasons are in the source next to the
ones that are in:

- **`AddHoldInvoice` / `SettleInvoice`** — a hold invoice accepts the payer's
  money and holds it without taking it. Whoever fails to settle holds someone
  else's money in an HTLC until its timelock runs out, and then the peer force
  closes the channel. A button for that in an interface with no shop behind it
  is a trap, not a tool.
- **`HtlcModifier`** — an interceptor for incoming HTLCs, as a bidirectional
  stream. It only works while something is listening at the other end: if it
  attaches and dies, incoming payments stall. A service that occasionally
  restarts would break receiving rather than improve it.

### Verified, not assumed

The payment hash travels as **base64** on these routes, not as hex the way it
does everywhere else in this codebase — they take it as a `bytes` field, and
LND's REST gateway decodes those with base64. Read out of the source for the
pinned versions rather than remembered: lnd v0.21.3-beta pins
grpc-gateway/v2 v2.16.0, whose `runtime/convert.go` tries standard base64 and
then the URL-safe alphabet, both **with** padding. The URL-safe form is
mandatory in the path — a `/` from the standard alphabet would cut
`/v2/invoices/subscribe/{r_hash}` in two, and writing it as `%2F` saves
nothing, because Go decodes the path before splitting it.

That is a class of defect the route guard cannot see: right path, right method,
unusable content — the same shape as the failure of 2026-09-15. There are
tests against the content now, each one proven red against a deliberately
broken version first.

## [1.1.0] — 2026-09-22

Two gaps found by measuring our own interface against what Bitcoin Core and
LND actually offer in their containers. Of LND's 141 REST routes we used 36;
`walletrpc` had 29 of 30 untouched and `routerrpc` 17 of 19.

### Added: raise the fee on a transfer that is stuck

The natural next question after "your transfer may be on its way" is "it is
stuck, now what". LND has had the answer all along in `BumpFee`; we never
offered it.

What it really does, and the interface says so before you press: your node
attaches a **second** transaction to your own change, so a miner can only take
both together (child pays for parent). The first one does not go away, and the
second one costs extra.

Three decisions worth stating:

- **The fee cap is mandatory**, with no default — the same call as the fee
  limit on a Lightning payment, for the same reason. Without one, LND takes
  what it considers necessary, which its own documentation puts at up to half
  the output.
- **The button only appears when it can work.** Bumping needs an output that
  belongs to us. If everything went out there is no change to attach to, so
  the panel states the reason instead of offering a button that is certain to
  fail.
- The field names come from LND's own interface description at the pinned tag,
  not from memory.

Behind the transaction PIN, checked first, like every other path that spends.

### Added: what your node has learned about routes

LND remembers, per pair of peers, up to which amount a forward carried and
from which amount it failed — and picks routes by that afterwards. The
original plan for this project called this "the real bottleneck" for routing,
and we had never once asked for it.

The useful part is not the list but the two amounts side by side: if "failed
from" sits just above "carried up to", the route is not broken but **empty**.
That is a liquidity question and it can be fixed.

The summary is computed on the node, not in the browser — an active node
remembers thousands of pairs. Read-only, so no PIN: a PIN you type for a piece
of information is one you will eventually type without thinking.

## [1.0.4] — 2026-09-22

The two findings from the audit that could not be proved on a laptop. Both
needed a real build and a stack coming up, so they waited until CI could be
watched. It could: the image built with `--require-hashes`, and the stack came
up with every container read-only.

### Added: the dependency tree is hash-locked

`requirements.txt` pins its direct dependencies with `==` and said so —
"so that a build today gives the same result in half a year". It did not.
Everything *behind* those names — `pydantic-core`, `h11`, `anyio` and a dozen
more — resolved fresh on every build.

`requirements.lock` now holds the whole resolved tree, twenty-three packages,
each with its checksums, resolved against **the image's** Python version
rather than whatever the maintainer happens to run. `pip install
--require-hashes` accepts only those exact files.

This covers what `pip-audit` structurally cannot: for a package that was
malicious when it was uploaded there is no advisory yet. `h11` sits in the
path of every request to the wallet interface.

The lock is generated, not maintained, so two guards keep it honest: every
pinned package must appear in it at the same version, and every package must
carry at least one checksum.

### Changed: all four containers run with a read-only root

Only the application did. `bitcoind`, `lnd` and `tor` had a writable root
filesystem — `lnd` above all, being the container that holds the wallet. Their
data lives in mounted volumes; what they need beyond that is a `/tmp`, and
they now get it as a `tmpfs`.

## [1.0.3] — 2026-09-22

### Audit of 2026-09-22 — the money paths

A deliberate audit of the six operations that move money, plus the claims the
interface makes. Seven findings, all fixed. The most expensive one first.

#### Fixed: a payment without an answer was reported as a failure

The backend was careful here. When LND does not answer in time it raises
`Beschaeftigt`, the endpoint turns that into HTTP 504, and the text for it
exists in both languages:

> "No answer within the waiting time. The payment may still be on its way —
> do NOT repeat it, check the channels instead."

That text was unreachable. The numbers did not line up:

| | |
|---|---|
| LND payment timeout | 60 s |
| plus slack | 20 s |
| **server answers after at most** | **80 s** |
| **interface gave up after** | **25 s** |

On abort there is no `detail`, so the handler fell through to a generic
"Error" — and the `finally` block re-enabled the button. The interface said
"that failed" about a payment that was in flight, and offered to repeat it.
A comment two lines from the call even said "a payment can be on its way for
up to a minute".

Money paths now use their own timeout, longer than the server's, and a shared
`geldfehler()` decides what a failure means. When nothing is decided — a
client abort *or* the server's own 504 — the panel says so and the button
stays locked. A guard test compares the two timeouts across the file boundary,
so they cannot drift apart again.

#### Fixed: two irreversible on-chain paths could not tell "timeout" from "gone"

`Beschaeftigt` inherits from `NichtErreichbar`. Paying an invoice and
rebalancing caught it separately; sending on-chain and opening a channel did
not, so a timeout became "LND is not answering" — which reads as "nothing
happened".

It matters more here than anywhere else: a Lightning invoice cannot be paid
twice, the payment hash prevents it. A second on-chain send is simply a second
transaction.

#### Fixed: the fee limit could not express "only if free"

`int(wunsch.gebuehrengrenze) or lnd.gebuehrgrenze(betrag)` — a zero, which is
a valid instruction ("pay only if the route costs nothing"), was replaced by
the computed default. The field is now `Optional[int]` defaulting to `None`.
The interface never sent the field at all, so nothing changes for it.

#### Fixed: one of the six PIN checks was not first

Deleting the wallet asked whether wallet work was running *before* checking
the PIN — while the comment directly below that line read "the PIN FIRST,
before any other check". The line contradicted the sentence explaining it.

#### Fixed: opening a channel did not check the minimum size

The estimate did; the open did not. Calling the endpoint directly went around
it.

#### Fixed: a language switch left two places in the old language

`zeichneGegenstellenwege()` built its list once ("once is enough") and the
list holds translated text. The switch clears four caches and redraws — this
function returned immediately, and nothing else touches that element. Whoever
switched to English kept that list in German until they reloaded. The same
applied to the `aria-label`s of the twenty-four seed fields, where only a
screen reader would ever have noticed.

The trap is documented in this repository, in `kennzahl()`. The lesson had
been learned in one place and not applied in two others.

### Audit of 2026-09-22 — what the interface claims

#### Fixed: "not measured" was displayed as a measurement

For a block this node did not witness, the backend deliberately sends `None`:

```python
# Explicitly None instead of zero: we were not there,
# and a zero would look like a measurement.
"bekannte_tx": None,
```

Four places in the interface rendered `bekannte_tx || 0` and showed
"0 / 2431 tx" — exactly the measurement the backend had refused to invent,
and for the one number a private node exists to produce. In the same table
row, `verweildauer_ms` from the same dict was handled correctly.

The strip now shows the total alone and explains in its tooltip why the other
number is missing; the table shows a dash like its neighbouring columns.

#### Fixed: two numbers the interface did not own

The dust limit (546 sat) and the restore scan window (2500 addresses) were
literals in the translations while the backend owned the real values. Rather
than plumbing a constant through an endpoint, a guard test now compares them
across files — both were verified to fail when the backend constant is changed.

### Checked and sound

- All 89 messages the backend can send have a text in both languages, so a raw
  key can never reach a user.
- Every message text containing a placeholder always gets that field filled.
- Of 400 element ids the interface looks up, none is missing from the markup.
- Of 286 interface functions, only two guarded themselves with "once is
  enough"; both are covered above.
- The five interface sentences that state a hard number about the network are
  correct: the ppm arithmetic, Core's 24-hour upload window, and that an
  exhausted budget stops only *historical* blocks.

### Audit of 2026-09-22 — sign-in, the PIN, and stored data

#### Fixed: the lockout counters could be outrun by running in parallel

Checking the lockout and recording the attempt were two separate steps with no
lock between them — and scrypt sits in that gap, which makes it a long moment.
Measured with forced interleaving rather than assumed:

| | allowed | actually got through |
|---|---|---|
| Sign-in, 6 simultaneous attempts | 1 | **6** |
| Transaction PIN, 5 simultaneous attempts | 5 counted | **3 counted, 2 lost** |

This is the counter standing between a hijacked session and the six operations
that move money. Both counters are now taken under one lock, and the attempt is
recorded *before* the expensive comparison rather than after it.

#### Fixed: failed sign-ins were counted under the name the attacker types

The dictionary grew without limit — one request per made-up name, no sign-in
required, on a container with a 400 MB limit that has already been killed once
for exactly this reason.

A simple cap would have been the wrong fix: entries could then be pushed out
deliberately, which would clear the lockout on the real account. There is
exactly one account here, so there are now two buckets — that account, and
everything else. A test covers the eviction attack specifically.

#### Fixed: the sign-in lockout did not survive a restart

Sessions are deliberately written to disk, with the reasoning that "a restart
can be triggered from the interface". The lockout was memory-only, so the same
restart cleared it. It is now persisted the same way.

#### Fixed: the HTLC table was never cleaned up

`htlc_aufraeumen()` existed and nothing ever called it, while its sibling has
been wired into the daily watcher all along. On a node that forwards payments a
row is written for every HTLC event — so the table grew without bound precisely
on the node doing what the software is for.

#### Fixed: a write transaction was held open across two RPC calls

Recording a block opened a write transaction and then computed the values for
the next call — including a fee lookup (30 s timeout) and a pool lookup (20 s).
The transaction could therefore stay open for up to fifty seconds while every
other writer gives up after twenty ("database is locked"). The lookups now
happen before the write.

#### Fixed: valid JSON that is not an object crashed the state load

`laden()` catches malformed JSON and starts over, which is the documented
policy. A file containing `null`, `42` or `[]` parses fine and then raised an
uncaught `AttributeError` — at startup, on the file whose loss costs the entire
setup.

Also: two cleanup functions lacked the `max(1, ...)` clamp their sibling has,
where a zero would have emptied the table.

### Audit of 2026-09-22 — the stack, setup and recovery

Both came through largely clean, which is worth recording as plainly as the
findings.

The **seed** has no leak path: the twenty-four words live only in an in-memory
holder, never reach the log, the state file or a response, expire after thirty
minutes, and the read-back check cannot be walked around — the four positions
are fixed before the question is asked, and wallet creation cannot reach the
words without that holder.

The **eclipse-attack gate** from the 2026-08-23 audit still holds, and more
strictly than "once": the one path that changes anything after setup
deliberately excludes the peer count, the upload budget and the RPC line.

`entrypoint.sh` targets the real service PID (it captures `$$` before `exec`,
which does not change the PID), the config file is swapped atomically so a
half-read is not reachable, and `.ready` is always written after `.conf`.
Every free-text value entering a config file is rejected if it contains a line
break, and `rpcallowip` cannot be widened to `0.0.0.0/0`.

Two things came out of it:

- The one writer in `nodeconfig.py` that did not defend itself like its
  neighbours now does. Not reachable today — every caller passes an internally
  computed path — but it was the exception in a file whose rule is the point.
- **`SECURITY.md` claimed "the setup is final".** That was no longer true, and
  it undersold the work: the narrow path exists precisely so the dangerous
  fields cannot be reached. Corrected.

### Audit of 2026-09-22 — the build path

See SECURITY.md for the detail. In short: every GitHub Action is now pinned to
a commit hash instead of a movable tag; `packages: write` belongs to the
publishing job alone rather than to the job that runs `pip install`;
`actions/checkout` no longer leaves the token in `.git/config`; upstream release
tag names no longer reach a shell (git permits backticks and `$` in tag names);
the mining-pool list is pinned to a commit instead of a moving branch; and
`renovate.json` was not valid JSON, so the component watching for new
third-party versions could not read its own configuration.

## [1.0.2] — 2026-09-21

### Fixed: an explanation that printed itself nine times

Reported from operation, with a screenshot: the paragraph under the network
fee median stood **nine times** in a row, filling most of the panel.

`zeichneNetzgebuehren()` runs on every refresh and attached that paragraph
with `zahlen.after()` — as a new sibling. Nothing ever removed it. The same
trap had already been hit once before in this project, which is why
`zeigeUebersicht()` carries the note "a fixed element instead of `.after()`".

### Changed: the fee spread is shown, not explained

The paragraph existed to explain why the median does not sit in the centre of
the interquartile range. The reaction to it was fair: *"what on earth is that
huge text? … couldn't you just do: 50 % 0–100, the other 50 % 100–600?"*

You can, and it is the better answer. The panel now carries a distribution
across five round steps — 0 · 1–9 · 10–99 · 100–999 · 1000+ ppm — as a slim
bar with the shares written beside it. It shows the skew at a glance and adds
what the paragraph never said: **where the mass actually sits.**

The shares are whole percentages that add up to exactly 100 (largest
remainder). Three thirds rounded separately would read 33 + 33 + 33, and
under a line that claims to be a distribution a reader who adds them up
deserves to be right.

Measurements taken before this version have no distribution stored; those
days keep the old interquartile sentence rather than showing an empty bar.

### Added: block time on the overview

On request from operation: how many blocks until the next halving, the
estimated date, and what the reward becomes.

All of it is arithmetic on numbers the overview already fetches, so the panel
costs no extra call. Three details are deliberate:

- **It counts from the header height**, not from our own verified height.
  During the initial sync the latter is years behind, and counting from it
  would describe a halving that happened long ago.
- **The pace is measured on this chain** — the real spacing over the last
  26,280 blocks (about half a year), not the textbook ten minutes. Why not
  the current difficulty period: this projects over more than a year, and
  retargeting pulls the two-week pace back to ten minutes every 2016 blocks.
  What half a year measures is the lasting deviation, and that is the figure
  this projection needs.
- **It says which of the two it used.** Before the sync completes no own pace
  is measurable; the panel then states that it is computing with the
  protocol's target spacing instead of claiming a measurement.

The estimate is given as month and year. Over more than a year, a day would
be a claim, not an estimate.

The reward is computed by integer shifting, the same way Core's
`GetBlockSubsidy` does it — 3.125 BTC is not representable in floating point,
312,500,000 satoshi is.

### Added: the application reports its own new versions

The version panel checked Bitcoin Core and LND but never SatoshiCortex
itself. A node could sit on an old version with a newer one published and the
interface would not mention it.

### Changed: the block view now shows what the application already knew

Each block in the strip carries its time, transaction count and fee total.
The header measures its own text and drops to a shorter form rather than
running into the neighbouring column.

### Added: `AGENTS.md`

Working conventions for coding agents, stating the decisions that look like
accidents: the source is German on purpose, there is no Docker socket, every
figure comes from your own node, large answers are streamed. All check
commands in it were executed before it was written.

## [1.0.1] — 2026-09-21

### Fixed: the price was never fetched on the overview

Reported from operation: the BTC price on the overview page seemed never to
load.

It never did. The panel (`#d-kurs-wert`, default "—") is filled by
`zeichneKursKurz()`, which is only ever called from `ladeKurs()`. And
`ladeKurs()` only ran when switching to the news or calculator view —
although its own guard clause explicitly permits the overview:

```js
if (ANSICHT !== "news" && ANSICHT !== "rechner"
    && ANSICHT !== "uebersicht" && !sofort) return;
```

A half-finished rebuild: the condition was widened, the call forgotten.
Anyone reloading and staying on the overview saw a dash forever; only a
detour into another view filled the panel.

`zeigeUebersicht()` now triggers it itself — not awaited, like the world map
beside it: the endpoint only reads from the cache.

Related question answered along the way — *"do I have to wait 4:30 min to see
the price?"* No. The five-minute cycle is the *refresh*. On startup the
application fetches once immediately, and a browser reload does not touch the
server's cache at all.

### Fixed: "middle of the network" was a label that contradicted itself

The fee panel showed `Median 100 ppm · middle of the network 1–600 ppm`, and
the question came promptly: reading "middle", you compute (1+600)/2 = 300 and
find 100 next to it.

Both numbers are right. 100 is the **median** — half of all directions charge
less — and 1–600 is the interquartile range. The median does not sit in its
centre because of the shape of the network: a great many directions stand at
zero or one ppm, and there is barely a ceiling at the top.

So the number was never wrong, its name was. The range now says *what* lies
in it ("the middle 50 %"), and where the median falls noticeably off centre,
a sentence below explains why — only then.

## [1.0.0] — 2026-09-19

### Fixed: a full mempool took the whole interface down

Reported from operation: with a full or nearly full mempool, the tile view
would not load any more.

It was not the tiles. The endpoint fetched `getrawmempool True` in one go —
the entire answer at once, and in three forms simultaneously: as bytes from
`read()`, as a string from `decode()`, and as objects from `json.loads()`.
Measured against Core's own field list (`rpc/mempool.cpp`, `entryToJSON`):

| Transactions | JSON | Peak while reading |
|---|---|---|
| 10,000 | 4.8 MB | 26 MB |
| 50,000 | 23.8 MB | 134 MB |
| 150,000 | 71.4 MB | **397 MB** |

The `app` container's memory limit is 400M. A full mempool was enough for the
OOM killer to take it — and because it carries `restart: unless-stopped`, the
whole web interface went away and came back. Not just the tiles.

The mempool is now read as a **stream**, the same way the LND network graph
already was: `rpc.Knoten.brocken()` reads the answer in chunks, and
`mempoolstrom.paare()` hands out one transaction at a time. What stays in
memory is the *output* — four numbers per transaction — not the input.

Measured after the change: **0.20 MB, whether the answer holds 500
transactions or 32,000.** Flat, not linear.

Two things that are deliberately not silent: an answer larger than any
plausible mempool (256 MB) aborts rather than being truncated, and a
connection that ends mid-document raises instead of returning a short list. A
tile view built from half a mempool would look right and be wrong.

While writing the test for this I first measured my own test harness — it
encoded the whole document inside the measurement, which made the parser look
like it was leaking. The fix was in the test; the note is here because the
mistake is easy to repeat.

### The release itself

First public release. Everything before this date happened in a private
repository and is not carried over — this is day one.

What the release contains:

### The stack

Four containers, all images built from source in this repository, no
third-party images, no `:latest` tags:

- **bitcoind** — Bitcoin Core, built from the official release. The build
  imports the builder keys from a pinned `guix.sigs` commit and requires at
  least three valid signatures.
- **lnd** — Lightning Network Daemon, GitHub release verified against the
  pinned Lightning Labs key.
- **tor** — Debian package, verified by apt against the Debian archive key.
- **app** — SatoshiCortex itself: setup wizard, dashboard, node operation.

No Docker socket. The application steers the services through files in a shared
volume; on a machine holding a Lightning wallet, a Docker socket would be
equivalent to root.

### Setting it up

`cp example.env .env`, `docker compose up -d`, open the web interface. A
seven-step wizard handles the rest: storage, performance limits, network
visibility, wallet software access, account. Everything it decides can be
changed later.

The chain syncs in the background — days to weeks. `lnd` runs from the start
and waits; nothing has to be installed afterwards.

### Running a node

- **Full archival node**, un-pruned, serving the whole chain to newcomers.
- **Reachable**, over clearnet and/or Tor. Tor-only needs no port forward at
  all: Bitcoin, Lightning and the watchtower each get their own .onion address.
- **Block filters** (BIP158) for light wallets.
- **Your own wallet software** — Sparrow and others — can use the node without
  a key ever entering it.

### Lightning

- Create a wallet with the seed on paper and a read-back check, or restore one
  from twenty-four words and a channel backup.
- Open and close channels, public or private, with an on-chain fee estimate
  beforehand.
- Pay and receive, issue invoices, rebalance liquidity between your own
  channels.
- Set fees per channel, or let the node measure the network median itself once
  a day and follow it inside a four-week band.
- Run a watchtower for other people's channels, and have your own watched.
- Channel backup pushed to a WebDAV target on every channel change.

### Safety

- Everything behind a sign-in, optionally through your own OIDC provider.
- A transaction PIN in front of the six operations that move money — and only
  those. Wrong attempts lock out with a waiting period.
- Deleting the wallet takes three things: PIN, wallet password, and typing the
  node alias.
- The seed is never stored — not in a file, not in the log, not in the state.

### Verified

Before this release the Lightning side was run against **real software in
regtest**: a real `bitcoind` and three real LND nodes, not mocks. All 38
Lightning endpoints were exercised, with the results checked against expected
values rather than just status codes.

The test that matters: the data directory was deleted outright, then restored
from the twenty-four words plus the channel backup. Same node pubkey, on-chain
balance exact, 563,459 of 566,527 sat recovered from the channel — a total loss
of 3,068 sat in closing fees.

The automated suite runs on every push: unit, integration and interface tests
with a coverage floor of 80 %.

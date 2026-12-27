# How messages are relayed

**Status:** the choice of path is written and tested in [reference/relay.py](reference/relay.py). The message format is a draft. The [hub program](hub/SETUP.md) follows sections 2 and 4 for public text only, and shows plain names, without the envelope. Nothing here has run over real radios.

## The idea

A **relay** is any [hub](HUB.md), tower or gateway with two or more connections. Relays tell each other which connections they have and who they can reach. When a message arrives, the relay picks the best path that is **allowed** to carry it.

```
Ana (HaLow) --> tower --LoRa--> tower --> ham gateway ~~~ ham gateway --> Ben (HaLow)
```

Ana doesn't need to know any of that. Her app shows what Ben can receive, and she presses send.

## 1. What each relay shares

- its connections, with the facts in [Connections](CONNECTIONS.md) and how good each one is now
- who is connected to it directly
- which outside addresses its gateways can reach

The newest report about a person wins. Relays share these rarely over slow connections, and only what changed.

## 2. Choosing a path

For each message, a relay:

1. **Drops it** if it has already seen the message, if it has expired, or if it has crossed too many relays.
2. **Rules out** every connection that can't carry it: voice on a slow connection, or a private message on one that must be readable.
3. **Picks the cheapest path** left. Cost is the airtime the message would use, including expected repeats. Slow, shared connections therefore get used only when nothing better reaches.
4. **Sends it on**, never back the way it came.
5. **Holds it** if the person can't be reached now, for up to 24 hours, or until it expires.

When a connection fails, the relay removes it and chooses again.

## 3. When no path can carry it as it is

The network must never change a message in silence. The sender's app is told, and offers what would work:

| Problem | What the sender is offered |
|---|---|
| Voice can't get through | Send text instead |
| Only a readable path exists | Send it readable, or wait |
| A gateway would have to translate it | Send it knowing the gateway can read it, or wait |
| No path at all | Hold it until there is one |

**Emergency messages** ask nothing. The user decides beforehand, in settings, whether an emergency text may be sent readable when that is the only way out.

## 4. Groups and Public

- A message to a group is sent once on each connection that leads to a member, not once per member.
- Public messages stay within the range the sender is allowed. Crossing to another kind of connection needs that connection's gateway to have Public turned on.
- Every relay remembers recent message IDs, so loops between connections die out.

## 5. Message envelope (draft)

Every message that crosses Winternet is wrapped the same way, whatever it travels on:

| Field | Size | Notes |
|---|---|---|
| version | 1 | |
| kind | 1 | Text, voice piece, live voice, delivery receipt, notice, reachability report |
| flags | 1 | Private, emergency, may be sent readable, came through a gateway |
| relays left | 1 | Goes down by one at each relay; dropped at zero |
| message ID | 8 | Random |
| from | 16 | Permanent ID of the sender, or of the gateway for outsiders |
| to | 16 | A person or a group |
| created | 4 | Time |
| lifetime | 2 | Minutes |
| content | rest | Encrypted from end to end if private |

That is 50 bytes before the content. A gateway swaps the envelope for its own network's format, and keeps the message ID so that repeats can be spotted.

People see only the name, such as `VE7ABC`. Which connection it came through goes in the envelope, not in the name.

## 6. Not settled yet

- how the sender's signature fits on slow connections, where 64 bytes is a lot
- a shorter envelope for LoRa and ham
- how large messages are cut up on each connection
- how reachability reports are signed, and how often they are sent
- how private messages work between two networks with different encryption
- how to stop one busy network from filling the others

# Joining, protocol version 1

How a radio or gateway connects directly to a Winternet tower, and the exact bytes it sends. The steps are the same over any connection. In this document, "radio" also means a gateway.

| Part | Status |
|---|---|
| 1-7: keys, notices and joining | Defined, and tested between two separate programs |
| 8: carrying it over each connection | Not settled |

It has not had an independent security review.

## 1. Conventions

- Numbers are big-endian. `u8`, `u16` and `u32` are 1, 2 and 4 bytes.
- `text` is a `u8` length, then that many bytes of UTF-8.
- `blob` is a `u16` length, then that many bytes.
- `time` is a `u32`: seconds since 1970, UTC. Zero means "not known".
- `A | B` means A followed by B.
- A decoder must refuse a message that is too short, too long, or has bytes left over.

**Labels.** Every hash and signature starts with a label, so one made for one purpose can't be used for another. `label(L, data)` is the ASCII text of L, one zero byte, then data.

| Function | Meaning |
|---|---|
| `H(L, data)` | BLAKE2b, 32 bytes out, no key, over `label(L, data)` |
| `K(key, L, data)` | BLAKE2b, 32 bytes out, with a 32-byte key, over `label(L, data)` |
| `Sign(L, data)` | Ed25519 signature over `label(L, data)`, 64 bytes |
| `Seal(key, context, data)` | ChaCha20-Poly1305 (RFC 8439) with a 12-byte zero nonce and `context` as the extra checked data |

During joining, each `Seal` key is used exactly once.

## 2. Identities

| Name | Size | How it is made |
|---|---|---|
| Signing key | 32 bytes | Ed25519 public key, made on the radio |
| Permanent ID | 16 bytes | First 16 bytes of the SHA-256 of the signing key |
| Network ID | 16 bytes | First 16 bytes of `H("Winternet network", owner's signing key)` |
| Hardware ID | 6 bytes | Set at the factory |
| Hardware tag | 16 bytes | First 16 bytes of `K(hardware secret, "Winternet hardware", hardware ID)` |
| Request code | 10 characters | From `H("Winternet request code", signing key)`: take the low 5 bits of each of the first 10 bytes, and look them up in `0123456789ABCDEFGHJKMNPQRSTVWXYZ`. Shown as `XXXXX-XXXXX` |

The **hardware secret** is 32 random bytes, one per network, known only to towers. It keeps stored hardware IDs from being read back.

## 3. Network key

The network key is a signed record. Admins and the owner make them.

| Field | Type | Notes |
|---|---|---|
| version | u8 | 1 |
| role | u8 | 1 radio, 2 tower |
| level | u8 | 0 none, 1 User, 2 Announcer, 3 Broadcaster, 4 Operator, 5 Admin |
| network ID | 16 bytes | |
| signing key | 32 bytes | Of the radio it is for |
| hardware tag | 16 bytes | Of the radio it is for |
| short number | u16 | |
| issued | time | |
| expires | time | |
| issuer | 16 bytes | Permanent ID of the signer |
| name | text | Up to 24 bytes |
| signature | 64 bytes | `Sign("Winternet pass v1", everything above)` by the issuer |

A key is always sent as a **credential**: `blob(key) | blob(issuing admin's own key)`. The second blob is empty if the owner signed the key.

**A key is good only if all of these are true:**

1. The network ID is this network's.
2. The owner signed it, or an admin did whose own key was signed by the owner, has role 1 and level 5.
3. If an admin signed it, "issued" falls within the admin's own key's dates.
4. A tower key has level 0. A radio key has level 1 to 5. Only the owner may sign level 5.
5. "Issued" is not more than 10 minutes in the future, and "expires" has not passed.
6. Neither its permanent ID nor its hardware tag is banned, and it was not removed (section 4).
7. The admin who signed it has not been removed or banned.

If the checker doesn't know the date, it must refuse.

## 4. Notices

A notice changes someone's standing. It is signed, so anyone may carry it between towers.

| Field | Type | Notes |
|---|---|---|
| version | u8 | 1 |
| action | u8 | 1 remove, 2 ban, 3 unban, 4 revoke emergency voice, 5 restore it |
| network ID | 16 bytes | |
| person | 16 bytes | Permanent ID |
| hardware tag | 16 bytes | |
| issued | time | |
| number | u32 | Goes up by one with each notice the signer makes |
| until | time | For revoke. Zero means until restored |
| signer | 16 bytes | Permanent ID |
| reason | text | Up to 60 bytes |
| signature | 64 bytes | `Sign("Winternet notice v1", everything above)` |
| signer's key | blob | The admin's own key. Empty if the owner signed |

**Applying notices**

- Check the signature, and that the signer was an admin on the day it was issued. Only the owner may sign an unban. Refuse a notice dated more than 10 minutes in the future.
- **The newest decision wins.** Compare "issued", then "number". On an exact tie, the stricter one wins. Notices can therefore arrive in any order, and repeating an old one does nothing.
- Ban, unban, revoke and restore apply to both the permanent ID and the hardware tag. Remove applies to the permanent ID, and to keys issued up to that time.
- Keep the owner's decisions apart from admins'. An owner's ban always stands until the owner lifts it. An admin's notice has no effect on another admin.
- From a removed or banned admin, refuse any restore, and anything dated on or after the owner's decision.
- Keep every notice still in force, and give them to neighbouring towers.

## 5. Joining a tower

```
radio                                           tower
  |  1 hello: one-time key                        |
  | --------------------------------------------> |
  |  2 reply: one-time key, sealed tower key      |
  | <-------------------------------------------- |
  |  3 proof: sealed network key, or a request    |
  | --------------------------------------------> |
  |  4 answer: sealed result                      |
  | <-------------------------------------------- |
```

The radio checks the tower before saying who it is, so a fake tower learns nothing.

**The running hash.** Both sides keep a 32-byte value `T`, starting as 32 zero bytes. `mix(T, data)` is `H("Winternet join transcript", T | data)`.

**1. Hello:** `u8 1 | network ID | radio's one-time X25519 key`

A tower ignores a hello with another version or network.

**2. Reply:** `tower's one-time X25519 key | sealed`

```
T      = mix(mix(zeros, hello), tower's one-time key)
shared = X25519(own one-time secret, other side's one-time key)
base   = K(shared, "Winternet join base", T)
key(U) = K(base, U, T)            for the label U and the current T

cred   = tower's credential
sealed = Seal(key("reply"), T, blob(cred) | Sign("Winternet join tower v1", mix(T, cred)))
T      = mix(T, sealed)
```

`shared` must be refused if it is all zeros. The radio must check that the credential is good (section 3), that its role is tower, and the signature. If any fails, it stops and sends nothing.

**3. Proof**

```
body   = u8 1 | hardware ID | blob(radio's credential)                      to join
      or u8 2 | hardware ID | signing key | text name | text note           to ask for access
sealed = Seal(key("proof"), T, body | Sign("Winternet join radio v1", mix(T, body)))
T      = mix(T, sealed)
```

The name is up to 24 bytes and the note up to 80. The tower must check the signature before anything else. If it fails, the tower must not answer.

To join, the tower then works out the hardware tag from the hardware ID it was sent, and checks that the tag isn't banned, that the key is good, and that the key holds the same tag.

**4. Answer:** `Seal(key("answer"), T, u8 result | blob(new credential))`

The credential is empty unless the result is 16.

| Result | Meaning | Result | Meaning |
|---|---|---|---|
| 0 | Joined | 9 | The admin who signed the key was removed |
| 1 | Badly formed | 10 | Banned |
| 2 | Tower doesn't know the date | 11 | Key belongs to another radio |
| 3 | Wrong network | 12 | Wrong role |
| 4 | Bad signature | 13 | Request is waiting for an admin |
| 5 | Not allowed | 14 | Too many requests |
| 6 | Not valid yet | 15 | Tower's storage is full |
| 7 | Expired | 16 | Approved; new key enclosed |
| 8 | Removed | | |

Each one-time key and each attempt is used once, whatever the outcome.

## 6. After joining

With `T` as it was for the answer:

| Key | Value |
|---|---|
| Radio to tower | `key("radio to tower")` |
| Tower to radio | `key("tower to radio")` |
| Context | `T` |

When a notice arrives, a tower must check again everyone who is connected, and disconnect anyone no longer allowed.

## 7. Asking for access

1. The radio joins with body type 2. The tower answers 13 and passes the request to the admins.
2. The person and the admin compare the request code.
3. If approved, the tower holds the new credential. The next time the radio asks, it gets answer 16.
4. The radio checks the credential, saves it, and joins again with body type 1.

## 8. Carrying it over each connection

Not settled yet:

- how these messages travel on each kind of connection: network name, addressing and ports
- cutting them up for slow connections. A tower's reply can be longer than one LoRa packet
- a hop tag that proves who sent each packet after joining
- the role of gateways. Until they get their own, a gateway joins as a radio

Messages between people are covered in [Relaying](RELAY.md).

## 9. Changes to the protocol

The version number goes up when old and new radios could no longer understand each other. A tower may accept more than one version.

# Rules

"Must" means a radio or tower that doesn't do it is not following Winternet. Numbers in brackets can be changed by each network's owner.

## 1. The network

1. Winternet must work with no internet, cellular service or central server.
2. Nothing on Winternet may connect it to the regular internet.
3. Each network has one **owner**. The owner's key defines the network. It must be kept off the towers and backed up offline.
4. The owner appoints **admins**. Only the owner can.
5. Winternet must accept different kinds of connection, and relay between them ([Relaying](RELAY.md)).
6. A **cluster** is a set of towers joined by connections fast enough for voice. Voice stays inside a cluster. Text goes wherever any connection leads.

## 2. Getting on

1. A device that connects directly to a tower, with no key, can only ask for access. Towers must drop everything else it sends, including text and emergency messages.
2. People on another network, such as MeshCore or ham, need no key. The gateway to that network does, and their messages are marked as coming from outside.
3. An admin approves each radio by signing a key for it. The key is tied to that radio's signing key and hardware ID.
4. Before approving, the admin compares a 10-character code with the person asking, face to face or by phone.
5. A tower must check the key every time a radio joins.
6. A key lasts at most one year, then must be renewed.
7. A radio can have one open request. A tower accepts at most (5) new requests an hour, and holds them for (7) days.
8. Hardware IDs must be stored in scrambled form and shown only to admins.

## 3. Levels

| Level | Public voice to nearby towers | Public voice to the area | Public voice to the cluster | Live voice in an emergency |
|---|---|---|---|---|
| No key, or banned | nothing | nothing | nothing | nothing |
| User | send | listen | listen | listen |
| Announcer | send | send | listen | listen |
| Broadcaster | send | send | send | listen |
| Operator | send | send | listen | listen |
| Admin and owner | send | send | send | **talk** |

- "Nearby" is your tower and its direct neighbours. "Area" is towers within 3 links.
- Everyone with a key can send private and group voice messages.
- An operator runs a tower and can manage only that tower.
- Towers must check the level on every voice message. Levels don't apply to text from other networks.

## 4. Removing and banning

| | Remove | Ban |
|---|---|---|
| Use it for | A lost radio, or someone leaving | Abuse |
| Can it come back? | Yes, with a new key | No, not even after a wipe |
| Who can do it | Owner or an admin | Owner or an admin |
| Who can undo it | - | Owner only |

1. A ban covers the hardware ID and the signing key. It never expires.
2. Towers must refuse a banned radio's access requests.
3. An admin can't remove, ban or revoke another admin. Only the owner can. No admin can undo an owner's ban.
4. When an admin is removed or banned, keys that admin signed stop working. Restrictions they made earlier stay.
5. The Public voice key must change after a ban.
6. A radio with changed firmware can lie about its hardware ID. It then looks like a new radio, and still needs an admin.

## 5. Messages

1. Voice is sent as recorded messages of up to 30 seconds, one at a time per person. There are no phone-style calls.
2. Private and group messages must be encrypted from sender to receiver. Towers can't read them.
3. Public is not private, and must be labelled that way.
4. The user must be told **Voice** or **Text only** before sending.
5. A message must never be changed, made readable or turned into another kind without the sender's agreement.
6. Text over MeshCore goes out as ordinary MeshCore messages under the sender's own name. Voice must never use the MeshCore channel.
7. A tower may hold messages for people who are offline, for (24) hours.
8. When the channel is busy, voice goes in this order: emergency live voice, emergency voice messages, one-to-one, group, Public.

## 6. Emergencies

1. Holding the emergency button for 3 seconds sends a text at once, then a voice message of up to 30 seconds if a connection fast enough for voice and a microphone are available.
2. Both go to the admins, the people the user chose, and the network's emergency channels. **Location goes only to admins and chosen people.**
3. Every admin must be alerted every time, and each use must be logged.
4. For abuse, an admin can revoke a person's emergency voice and channel messages. Private emergency texts to admins and chosen people stay on.
5. A revoke must survive a wipe.
6. Only the owner and admins can talk live, only while an emergency is open, one at a time, for up to 60 seconds. An emergency closes after 1 hour unless extended.
7. Each person can send (3) emergency voice messages until someone answers.
8. The emergency screen must say: **"This does not call 911."**
9. An emergency text should go out by every connection that can carry it. Delivery isn't guaranteed, and no product may promise that it is.

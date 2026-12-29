# Phone Link

A phone on the same Wi-Fi sees what NEXUS is doing and, where the user lets it, gives it orders, is spoken to, switches the
computer off and exchanges files with it. This file is the design. **All four steps are built: watching (0.3), orders and a
yes or no (0.8), power, files and speaking (0.9). It is off until it is turned on, and no real phone has tried it.**

## What is built

Where this section and the plan below differ, this section is what the code does (`backend/nexus/phone/`).

| Part | What it does | Checked by |
| :-- | :-- | :-- |
| Off by default | Nothing listens on the network until it is turned on in **Settings, Phone**, on a page that says what it opens. It is turned off there, or from the icon near the clock, and that closes every connection at once | `test_phone_link.py`, `test_phone_real.py` |
| Only at home | It listens on one network card, on the network where it was turned on, recognised by its router. On another network it stays closed. On Windows it also stays closed on a network that Windows calls public | `test_phone_link.py`, `test_phone_network.py` |
| The gate | A connection from outside that network is closed before a byte of it is read. The server that answers phones listens on this computer only. A connection that says nothing, a flood, or too many from one address are dropped | `test_phone_gate.py` |
| The certificate | A root that the phone is told to trust once, and whose key is thrown away after one signature. The key that stays can only vouch for this computer's local name and for private addresses. Checked with OpenSSL: a stolen key cannot vouch for a website | `test_phone_identity.py` |
| Two codes | The first opens a plain page that hands out the certificate, with the fingerprint to compare on the screen of the computer. The second holds the address and a code of eight characters, good once, for two minutes, five tries | `test_phone_pairing.py`, `test_phone_door.py` |
| A yes at the desk | The phone and the computer each work out six digits. Nothing is paired until somebody at the computer has said that they are the same | `test_phone_door.py`, `e2e/journeys.spec.ts` |
| Signed messages | Each message is signed with a key that cannot be copied out of the phone, and carries the time and a number that only goes up. A copy, a late message and a removed phone are refused | `test_phone_messages.py`, `test_phone_door.py` |
| What a phone may ask | A short list of messages and the page. Nothing else exists there: no route of the window can be reached | `test_phone_door.py` |
| Three rights | Orders, power and files, each chosen for each phone at the desk and taken back there at any time. A phone that was just paired may give orders if the desk said so. Power and files are off until somebody turns them on | `test_phone_door.py`, `e2e/journeys.spec.ts` |
| Orders | An order is read, planned, judged and written down like one that was typed, with the name of the phone on it. The answer comes while it is written, the steps as they are done. A copy of an order is not carried out twice | `test_phone_orders.py`, `test_phone_door.py`, `e2e/journeys.spec.ts` |
| Yes and no | To a step that can be taken back, in the user's own folders. What deletes, sends or ends says that it waits at the computer, and the question is in front of whoever goes there. The yes carries the mark of what the phone showed | `test_phone_orders.py`, `test_phone_sight.py` |
| Power | Lock, sleep, restart and shut down, under “More” on the phone or as an order. Each but the lock is asked again on the phone, with what becomes of the programs. Without the right to do so the question waits at the computer | `test_phone_orders.py`, `e2e/journeys.spec.ts` |
| Files to the computer | Up to 200 MB each, in pieces of 4 MB, each of them signed. They land in `Downloads/NEXUS` and nowhere else, under the last part of their name, never in place of a file that is there. On Windows they carry the mark of a download, so what can be run is asked about by Windows, too | `test_phone_parcels.py`, `check-phone.ps1` |
| Files to the phone | “Send me the contract” offers one file by its name. The phone cannot ask for a path, and gets the file only as it was when it was offered, for half an hour. Folders of keys and files of secrets are closed, as everywhere | `test_phone_parcels.py`, `test_phone_orders.py` |
| Speaking | One touch on the microphone of the page. The sound of a sentence goes to the computer, is understood there by the same hearing as at the desk and is dropped. The end of the sentence is heard as it is there. The answer comes back as sound, in the voice of the desk, and the phone listens again. The computer stays silent. A dark screen, another application or a touch ends it | `test_phone_speech.py`, `e2e/journeys.spec.ts` |
| One conversation | A phone goes on where it was, or where the computer was in the last half hour, so “stop it” is about that. The window at the desk follows, unless somebody writes there, and reads none of it aloud | `test_phone_orders.py`, `e2e/journeys.spec.ts` |
| What a phone sees | The state of the voice, the processor, memory, disk and battery, the running plan by its titles, and the last six lines of the conversation, with secrets taken out | `test_phone_sight.py` |
| Never unnoticed | A mark in the window and in what the icon near the clock says, a notice the first time each day, and the sealed log | `test_phone_link.py` |

**Tried:** every part by its tests; the whole way, from the first code to the removal, by a browser on the
WebKit engine with the size and the name of an iPhone, against the real service over real TLS
(`e2e/journeys.spec.ts`); the certificate chain by OpenSSL, in Python and in Node; and the installed program on
the Windows machine of GitHub, where .NET plays the phone: the door opens on a private network and stays closed
on a public one, Windows accepts this computer at its address once it trusts the certificate and not before, a
phone is paired, reads the state with signed messages, gives an order once it may, sends a file and gets it back byte for
byte, and is removed (`scripts/windows/check-phone.ps1`). No test switches a computer off: that order is tried on a
pretend one.

**Not tried:** a real iPhone. What iOS does with the certificate profile and its trust setting, what the Home
Screen keeps, how Safari behaves in a pocket, whether its microphone and its loudspeaker work together in a page that was
added to the Home Screen, and what the firewall of Windows does with a second device are unknown until somebody tries them.

## What it is, and what it is not

| It does | It does not |
| :-- | :-- |
| Show the state of the computer and the progress of a plan | Reach the computer from outside the home network |
| Take an order, typed or spoken into the phone | Give the phone a way around the permissions of the desktop |
| Approve a step that is easy to undo | Approve a step that deletes, sends or ends something: that stays a click on the computer |
| Lock, sleep, restart or shut down the computer, after a second tap | Switch the computer **on** (see below) |
| Send a file to the computer, or open an address there by an order | Read files of the computer that were not offered to it |
| Listen while its page is open and the microphone was touched | Listen in a pocket, or with the page closed: iOS allows no page to do that |

**Switching the computer on** needs Wake-on-LAN: a special packet sent on the local network to a computer whose
network card stays awake. A web page cannot send it, and a sleeping NEXUS cannot receive an order. It works
only if the computer supports it and something else that is always on sends the packet (a router, or a small
always-on device). That is a separate piece of work, and it is not promised here.

It is a web page that the phone adds to its home screen (a PWA). No App Store, no account, no cloud.

## The door

The service of NEXUS listens on `127.0.0.1` only, with a key that changes at every start. **That does not
change.** The phone never talks to that service.

A second, small listener, the *door*, is added:

- **Off by default.** It is turned on in Settings, by hand, on a page that says what it opens. It can be turned
  off at any moment, and that closes the listener.
- It listens on the address of one network card on the local network, never on all of them, and answers only
  to addresses of a private network. A port that was forwarded on the router by mistake reaches nothing.
  NEXUS never opens a port on a router itself.
- It knows a short list of messages and nothing else. It is not a copy of the local interface: there is no way to
  call an arbitrary route through it.
- Every message that asks for something becomes an order with its origin written on it (`phone`, and which
  phone), and goes through the same reading, plan, permission and sealed log as an order typed at the desk.

```
iPhone (PWA) ──HTTPS, signed messages──▶ door ──order, origin: phone──▶ operator ▶ planner ▶ policy ▶ runner
                                           │                                              │
                                           └────────── state, progress, questions ◀───────┘
```

## Encryption and who is who

A page on a phone can only keep keys, speak into a microphone and work as an installed app when it was loaded
over HTTPS. Encryption written in the page itself, over plain HTTP, would not help against somebody on the
same Wi-Fi who changes the page on its way. So the door speaks **HTTPS only**.

1. **A certificate authority of its own, with a short reach.** The first time the door is turned on, NEXUS
   makes one. Its certificate is limited by name: it can only vouch for this computer's local name and for
   private addresses, never for a website. Its key stays on the computer, in the keyring of Windows.
2. **Trusted once, by hand.** The phone installs that certificate as a profile. NEXUS shows the beginning and
   the end of its fingerprint, and iOS shows the same when it asks. Comparing them is what rules out somebody
   in between at that one moment. This is the only step with friction, and it is said plainly.
3. **Pairing with a QR code.** NEXUS shows a code that holds the address and a secret that is good once, for
   two minutes. The page makes a key pair that cannot be taken out of the phone (WebCrypto, not extractable),
   sends its public half with the secret, and NEXUS asks at the desk: *“Pair Sara's iPhone? Both screens show
   493 201.”* Only a click at the desk finishes it.
4. **Every message is signed** with the key of that phone, and carries the time and a number that only goes
   up. A message that is old, repeated, or signed by a phone that was removed is refused.

## What a phone may do

Every paired phone sees the state of the computer, the running plan and the last answers. The rest is chosen at the desk
for each phone, and changed there at any time:

| Right | Lets the phone |
| :-- | :-- |
| Give orders | Write or speak an order, which is planned and judged like any other, and say yes to a step that is easy to undo. Never to one that deletes, sends or ends something |
| Switch this computer off | Lock, sleep, restart, shut down. Each but the lock asks again on the phone, and all are written in the sealed log |
| Exchange files | Give the computer files of at most 200 MB, into `Downloads\NEXUS` only, and get the one file that an order named |

A phone can be removed in Settings with one click. From that moment its key is worth nothing.

## What could go wrong, and what stands against it

| Threat | Defence |
| :-- | :-- |
| Somebody on the Wi-Fi reads or changes the traffic | HTTPS with a certificate the phone was told to trust by hand |
| The certificate authority is stolen from the computer | It can only vouch for local names and private addresses, so it cannot pose as a website. It is remade in Settings, and every phone is then paired again |
| A stranger tries to pair | The secret lasts two minutes and works once, five wrong tries close pairing, and the desk has to confirm |
| A stolen or copied message is sent again | Time and a rising number in every signed message |
| A lost phone | Removed at the desk with one click. Its key cannot be copied out of it |
| The page is tricked into sending an order (XSS, a hostile link) | A strict content policy, no outside scripts, and orders are signed by a key that scripts cannot read |
| The phone asks for something dangerous | It is an order like any other: the policy decides, and what changes or removes something needs the desk |
| A file with a path in its name, or a huge one | The name is reduced to its last part, the folder is fixed, the size is limited, nothing is overwritten, and 500 MB of the disk stay free |
| A file that does harm when it is opened | It is treated like any download: Windows warns before it runs, what is written in it gives NEXUS no orders, and nothing opens it by itself |
| A phone that was lent switches the computer off | Power is a right of its own, off by default, and each use asks once more and is in the log |
| Somebody listens through the phone | The page opens the microphone after a touch and closes it with the page, iOS shows it, and no sound is kept |
| A flood of requests | Limits per phone and per address, and a queue that does not grow |
| Nobody notices that a phone is connected | A mark in the window and on the icon near the clock, a notice the first time each day, and the sealed log |
| The door reachable from the internet | Private addresses only, no port forwarding by NEXUS, and off by default |

Access from outside the home is a different feature with a threat model of its own. It is not part of this.

## Steps

Each step was finished and tested before the next one began.

1. **The door, the certificate, pairing, the list of phones, and a page that only shows.** (0.3) State of the
   computer and of the running plan. Tests: expiry, replay, removal, limits, a browser that plays the phone
   over HTTPS.
2. **Orders and answers.** Typed orders, live progress, approvals of steps that are easy to undo. (0.8)
3. **Power.** Lock, sleep, restart, shut down with a second tap. (0.9)
4. **Voice and files.** One touch, and the phone listens and answers aloud, with the hearing and the voice of the computer. A
   file in either direction. (0.9)

What can be checked without a phone is checked by tests. What cannot (installing the certificate on iOS, the
home screen, a real Wi-Fi, a real microphone) is tried on a real iPhone, and written down as tried or not tried.

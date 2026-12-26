"""Phone Link: a phone on the same network sees what NEXUS is doing.

Nothing here listens until the user turns it on, and the service that the window talks to is never the one a phone
reaches. The parts, from the network inwards:

    gate      who may come in at all, decided before a byte is read
    identity  the certificate that tells a phone it is talking to this computer
    pairing   how a phone becomes known: a code from the screen, and a yes at the desk
    messages  what makes a message count: a signature, the time, and a number that only goes up
    door      the few things a phone may ask for, and nothing else
    link      turns all of it on and off, and tells the window what is going on
"""

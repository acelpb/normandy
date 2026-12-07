---
layout:     Post
title:      "Self-Hosting in my basement, Chapter 1: Securing the Foundation"
subtitle:   "TL/DR: Amateur Paranoia | Secure Boot, TPM, Watchdog | migrating stuff."
date:       2026-12-06 18:00:00
author:     "Augustin Borsu"
---
TL/DR: Amateur Paranoia | Secure Boot, TPM, Watchdog | migrating stuff.


For the last ten years, I've been running my own hybrid cloud with an ARMv7 QNAP NAS in my basement and a dedicated VPS with OVH. During these years I've tried many different things, running an Arr stack, hosting a data science platform for open source work with a few colleagues, and tried a few things in between. In the end, what I really run is a Nextcloud Hub server and a few websites, all this for friends and family. I also run a self-hosted mail server strictly for my personal use.

My current setup has been frustrating me for the last couple of years. My QNAP NAS runs ARMv7 with a U-Boot loader, which makes switching to a major Linux distribution difficult. It has made me dependent on the QNAP ecosystem, and it has been harder and harder to find software binaries compatible with it. On the OVH side, some bad choices have led to an expensive setup when it comes to storage.

So, finding myself in need of new projects and since I enjoy migrating infrastructure so much at work, I decided to upgrade my NAS, and since I needed a positive business case to convince my stakeholders, I calculated that if I manage to bring everything back into my basement, the cost of the new hardware should be paid back in 14 months. What a steal!


## The new home

After a bit of research I picked a **UGREEN DXP4800 Plus**: four drive bays (room to grow), an x86_64 CPU (no fighting with ARM packages), and, importantly, it lets you wipe the vendor OS and install your own. I intend to keep it about as long as I've had my QNAP NAS so 8 to 12 years. On top of the 4 HDD bays, the NAS has room for 2 M.2 drives and RAM can be expanded to 64GiB (two slots DDR5).

![The black UGREEN DXP4800 Plus , with the old white QNAP NAS behind it and the network cabinet on the left](../../assets/self-hosting-ch1/nas-basement.jpg)

*The new NAS, with its QNAP predecessor in the background.*

So, I installed it in my basement, transferred my existing drives and started a first setup. I really wanted to run NixOS. NixOS is a declarative, reproducible Linux distribution. You have a configuration file, point it at a machine, and it manages everything: software installation, configuration, availability, logging ... everything!
I love the fact that I can add or remove services without worrying about leaving orphaned files all over my system.

With the NAS purring in the basement, I sat down at my desk upstairs and started the conversion. Claude did most of the work. Not only did it help me plan for a way to convert the NAS without using a USB key as an installation media, it also alerted me to some specificities of my new toy.

**The watchdog.** The firmware leaves a hardware watchdog running. This acts as a dead man's switch. Unless something regularly presses on the pedal, the NAS reboots after about three minutes. This is super useful, as it means I won't have to go down to the basement if the system becomes unresponsive, but I had imagined a system that stays up for longer than 3 minutes at a time. A quick fix, kernel module (`it87_wdt`) and one line of systemd config and the watchdog is now fully supported.

Converting the NAS was actually quite straightforward, using [nixos-anywhere](https://github.com/nix-community/nixos-anywhere) and [kexec](https://wiki.archlinux.org/title/Kexec) which allowed me to run from RAM. Once decoupled from any drive, I was able to wipe the NVMe SSD and do a clean install. The whole thing took less than 2 hours and I didn't have to physically interact with the device.

So, I now have a nice box filled with my precious data. Before doing anything else with it, I wanted three things:

1. Everything encrypted at rest: steal the box, get no data.
2. Everything encrypted in transit: nothing readable on the wire.
3. Nobody gets in without a key: no passwords anywhere.

## Encrypting the system disk, without touching the box
I will spare you how I converted the data disks from QNAP's mdadm RAID to a ZFS pool. It involved some un-RAIDing, and dangerous copying of data using nothing but rsync and some checksums. Hopefully I won't discover any data corruption down the line, but I now have a nice encrypted ZFS pool aptly named `tank`.

Encrypting a disk normally means reinstalling. If you think about it, I really should have done that directly when installing NixOS. Hindsight is 20/20.
Instead I basically redid the same thing, but this time I didn't wipe the SSD, I encrypted it.
To summarize: 

- **A RAM-only system.** Just like before, a tiny NixOS that runs entirely from memory and `kexec` swaps the kernel in place.
- **Encryption in place.** `cryptsetup reencrypt` converts the existing partition to LUKS2 without moving the data elsewhere. You shrink the filesystem a bit to make room for the header, and off it goes.
- **Back to the real system,** which now asks for a passphrase at boot. The initrd starts a temporary SSH server just so that I can remote in and enter the passphrase.

About an hour of downtime, no reinstall, and a backup of the SSD on `tank` just in case.

## Secure Boot, with my own keys
An encrypted disk is great until someone swaps the boot loader for one that records your passphrase. That's what Secure Boot is for: the firmware only starts software signed by keys it trusts.

I generated my own keys with `sbctl` and enrolled them in the firmware (keeping Microsoft's next to them, which firmware updates and some hardware rely on). The usual way to get Secure Boot on NixOS with systemd-boot is Lanzaboote, a community project that isn't part of NixOS (it requires a community flake or package).
Instead, I used [Limine](https://limine-bootloader.org), whose secure boot support is built into NixOS. Limine also stores a hash of every kernel and initrd it is allowed to boot, and its config (including the kernel command line) is baked into the signed binary. The boot menu editor is off. If anything in that chain changes, it doesn't boot.


## Letting the TPM type the passphrase

Typing a passphrase over SSH at every reboot gets old fast, and updates mean reboots. Again, AI to the rescue. My trusty sidekick informed me that my NAS has a TPM (Trusted Platform Module). Imagine a boot ledger that can only be added to. And you can store secrets that can only be accessed if certain conditions are met. 

I used two steps to automagically unlock the system disk.

- **PCR 7** checks the Secure Boot state and keys. If Secure Boot is off or the bootloader is using another key than mine, the TPM record in PCR 7 will not unlock the key. Only if PCR 7 has been properly filled, is the key of the LUKS encrypted partition accessible on request.

- **PCR 15**. Once systemd has unlocked the system disk, it writes a fingerprint of the disk key into PCR 15. The condition for the LUKS key to be accessible is for PCR 7 to be correctly filled AND PCR 15 to be empty. From then on, nothing running on the machine, not even root, can get the TPM to release the key again until the next reboot.

This did require ... two tries. It turns out systemd only fills PCR 15 automatically when the machine boots through its own boot stub, but since I used Limine I had to set a kernel parameter, `systemd.tpm2_measured_os=1`.

## The data key leaves the building

Now the big one. We could of course use the same mechanism to unlock the `tank` ZFS pool. But being an amateur paranoid, I decided to use two-device unlocking (kind of like two-factor authentication) before releasing the goods. 

The pool now requires a key of 64 random hex characters to unlock, and this is stored in my personal password manager. After a reboot:

1. Everything on the SSD starts: DNS, monitoring, the web server. `tank` stays locked, and Nextcloud waits for it.
2. My phone gets a push notification (through [ntfy](https://ntfy.sh)): "tank is locked". Again every hour until it is unlocked.
3. Tapping it opens a small unlock page. The password manager fills in the key, I press the button, and the pool unlocks and Nextcloud starts.

The page runs as an unprivileged, heavily sandboxed user. It can't touch ZFS itself: it passes the key over a local socket to a tiny root helper that only understands two commands, "status" and "unlock". nginx limits the number of attempts, and the page logs nothing.

So for the price of tapping a notification after each reboot, someone who walks off with the NAS gets a system that boots to a login they have no key for, and data disks whose key isn't in the box.


## Encrypting what goes over the wire

The checklist for traffic was shorter but touched everything:

| What | Before | Now |
| --- | --- | --- |
| SSH | keys, but keyboard-interactive still allowed | keys only, every other method closed |
| Web | HTTP and HTTPS | HTTP only redirects to HTTPS, HSTS, unknown names refused |
| Grafana | `http://` on the local name | its own HTTPS name, home network only |
| DNS | plain DNS | DNS-over-TLS to Quad9, for the NAS and for the ad blocker |
| Time | plain NTP | NTS (authenticated time) with chrony |


## Where things stand
- Secure Boot enforced, with my own keys.
- System disk encrypted, unlocked by the TPM only on an untampered boot, or with a passphrase over SSH.
- Data disks encrypted, with the key off the machine and unlocked from my phone.
- SSH by key only, HTTPS everywhere, encrypted DNS and time.

I recently shared an article: [AI made self-hosting fun again](https://janlukas.blog/posts/ai-self-hosting) and I couldn't agree more.
This would have taken me at least a month of tinkering on my own. And probably I would have ended up setting up a screen downstairs to try and debug unsuccessful Secure Boot. I did all of this with Claude Code and it went like a breeze. What took me the most time was recovering after I forgot my LUKS password ... which I could swear I had written down but clearly hadn't.

## What's next

I now want to figure out how to migrate Nextcloud from OVH to my local setup. By default Nextcloud leaves files accessible on the drive, so the root user can read everyone's files. Let's see what we can do about that.

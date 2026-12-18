---
layout:     Post
title:      "Self-Hosting in my basement, Chapter 2: Bringing Nextcloud home"
subtitle:   "TL/DR: Apps and Collabora go native | seed, sync, switch | a paranoid review | why the IP stays dynamic."
date:       2026-12-14 18:00:00
author:     "Augustin Borsu"
---
TL/DR: Apps and Collabora go native | seed, sync, switch | a paranoid review | why the IP stays dynamic.


In [Chapter 1]({filename}2026-12-06-Self-Hosting-in-my-basement-CH1.md) we ensured a secure foundation. Second step bringing back my data.
The goal of the week-end was to transfer nextcloud running on OVH to the NAS. 

![Nextcloud's Files app in dark mode, showing a Documents folder whose subfolders are named with emojis](../../assets/self-hosting-ch2/nextcloud-files.png)

*Same Nextcloud, same files, now served from the basement.*

Migrating was surprisingly uneventful.
Using NixOS means that the whole setup is actually defined in two files: [nextcloud.nix](https://github.com/acelpb/acelpb/blob/master/modules/nextcloud.nix) and [collabora.nix](https://github.com/acelpb/acelpb/blob/master/modules/collabora.nix).

NixOS is a [declarative linux distribution](https://nixos.org/guides/how-nix-works/). It sits in the same niche as Ansible or Terraform: describing what a server should look like.
But just as programming languages can be split into imperative, functional, and even logic languages like Prolog, these tools take different approaches.

Ansible is the imperative one: a playbook is a list of steps run in order on a machine, and the result depends on what was already there.
NixOS is the functional one: the configuration is an expression, the whole system is built from it, and the same configuration always gives the same system.

At the end of the day, NixOS gives you guarantees that are very hard to get from an equivalent Ansible playbook.
Everything installed on the system is defined in the configuration: add something and it appears after deployment, remove it and it is gone.
With Ansible, deleting a task from the playbook does not undo what that task did. Unless you remember to write a second task to remove it, the package or config file stays on the server, and those leftovers pile up over the years.

To give you an idea, a working Nextcloud in NixOS is a handful of lines in your config:

```nix
services.nextcloud = {
  enable = true;
  package = pkgs.nextcloud35;
  hostName = "cloud.example.com";
  database.createLocally = true;
  config = {
    dbtype = "pgsql";
    adminpassFile = "/run/secrets/nextcloud-admin-pass";
  };
};
```

NixOS takes care of the rest: PHP and its extensions, nginx, PostgreSQL, the background jobs, file permissions.
The equivalent Ansible playbook has to spell out each of those steps: install PHP and a dozen extensions, configure nginx and PHP-FPM, create the database and its user, download and unpack the Nextcloud archive, fix file ownership, run the installer, set the trusted domains, and add a cron job for background tasks.
That is easily a few hundred lines of YAML. Remember also that for every update, every change that will come, just removing the line does not remove what it did.


## Two big changes compared to my previous setup

### 1. Nextcloud apps are declared in Nix

In the past, I installed Nextcloud apps by clicking through Nextcloud's app store.
That has its advantages: Nextcloud checks for app updates on its own, so you always get the latest version.
But apps that work with photos or videos broke more often than not, because the tools they rely on, like ffmpeg or exiftool, were not in Nextcloud's PATH.

Now the apps are part of the configuration, like everything else, and if one needs ffmpeg, it's just one more line:

```nix
services.nextcloud = {
  extraAppsEnable = true;
  extraApps = {
    inherit (config.services.nextcloud.package.packages.apps)
      calendar contacts deck forms memories news polls richdocuments spreed tables;
    # Not packaged in nixpkgs: fetched from its release page.
    shopping_list = pkgs.fetchNextcloudApp {
      url = "https://github.com/otherworld-dev/Shopping-List/releases/download/v1.13.1/shopping_list.tar.gz";
      hash = "sha256-...";
      license = "agpl3Plus";
    };
  };
  settings = {
    # Video thumbnails, and the tools the Memories photo app needs.
    preview_ffmpeg_path = "${pkgs.ffmpeg-headless}/bin/ffmpeg";
    "memories.exiftool" = "${pkgs.exiftool}/bin/exiftool";
  };
};
```

Most apps are already packaged in nixpkgs and just need to be listed. The few that aren't need a URL and a hash, which is tedious to write by hand. With AI writing those entries for me, declaring every app, and keeping them up to date, became much easier.

<!-- REVIEW (remove before publishing): Fine as is. If you want to be complete: pinned by hash means it can't change silently, but the shopping list app is still third-party code running with access to everyone's files. Pinning is integrity, not trust. -->

### 2. Collabora runs as a native service

[Collabora Online](https://www.collaboraonline.com/) is the office suite behind Nextcloud's document editing: it's what opens a `.docx` or `.odt` in the browser (just like Sharepoint).
When I first set up the VPS, NixOS had no module for it, so I ran the official Docker image:

```nix
virtualisation.oci-containers.containers.collabora = {
  image = "docker.io/collabora/code:latest";
  ports = [ "127.0.0.1:9980:9980/tcp" ];
  environment = {
    server_name = "collabora.acelpb.com";
    extra_params = "--o:ssl.enable=false --o:ssl.termination=true";
  };
};
```

A `services.collabora-online` module [arrived in NixOS 24.11](https://nixos.org/manual/nixos/stable/release-notes.html) (November 2024), so on the NAS it's a regular NixOS service:

```nix
services.collabora-online = {
  enable = true;
  settings = {
    server_name = "collabora.acelpb.com";
    ssl = { enable = false; termination = true; };
  };
};
```

Same settings, but instead of having a daily restart that pulls the `latest` tag and praying that nothing breaks, Collabora is now updated with the rest of the system, and can be rolled back with it if anything breaks.

Moving Collabora out of Docker also gave me my favourite bug of the day. Collabora was configured to listen on loopback only, and nginx in front of it answered `502 Bad Gateway`. Collabora was listening, nginx was connecting... to `127.0.0.1`. Collabora's "loopback" means `::1`, the IPv6 loopback, only. One character in the upstream address.

I briefly considered switching to [Euro-Office](https://en.wikipedia.org/wiki/Euro-Office), the office suite launched in March 2026 by Nextcloud, IONOS and other European companies. It is a fork of ONLYOFFICE, and since this summer it is the default engine of the Nextcloud Office app. Collabora is still supported, though, and Collabora works.

As they say: *never touch a working system!*


## Migrating the Data

Once I was satisfied that the NAS was up and running, it was time to transfer the data, the database, and point the domain name to the NAS.
For my ~20 users and 300 GB of photos and documents, the update was supposed to be seamless, the same apps, the same accounts, the same files, and without anyone in the family having to reconnect their devices.


### Don't copy what you already have

The obvious plan is to rsync everything from the VPS to the NAS. Over a home connection, that can take a while.
Thankfully, my old QNAP NAS had been pulling a daily backup of the VPS until it was decommissioned, so I already had a copy that was *only* a couple of weeks old.

So the final runbook was:

1. Restore the files from that backup, locally, at disk speed.
2. Put both Nextcloud instances in maintenance mode.
3. Rsync the difference from the VPS over SSH: only two weeks of changes.
4. Copy the PostgreSQL database (less than 1 GB) with `pg_dump` on the VPS and `pg_restore` on the NAS.
5. Rename the storage in the `oc_storages` table to the new data path. Nextcloud identifies its storage by its path: without this, it sees a brand-new empty disk, and rescanning would give every file a new ID, losing shares and favourites.
6. Take the NAS out of maintenance mode.
7. Check that everything works on the NAS.
8. Point the DNS records for `cloud.acelpb.com` to the NAS.

Not even an hour on Sunday morning, and everything was back up and running.






## Hardening it all

Everything worked. Before calling it done, I asked Claude to review the changes, with my starfish prompt (any resemblance to a colleague is purely facetious): *"You are a professionally paranoid security architect. Inspect everything, challenge everything, and make sure that every attack vector, no matter how unlikely, is assessed."*
It found real problems, almost all of them in Collabora, and almost all of them defaults. I ran that loop a few times, fixing things along the way.

### Fixed

**Anyone could make my NAS convert documents.** Collabora has a few endpoints that take an uploaded file and hand it back converted: to PDF, as a thumbnail, as a list of links. Nextcloud uses them for previews. Collabora has its own allowlist for who may call them, but behind a reverse proxy every request comes from the proxy, so the allowlist lets everybody through. I had blocked `/cool/convert-to` in nginx. Testing showed that the old `/lool/convert-to` name still worked, and so did four other endpoints. In other words: an unauthenticated upload straight into LibreOffice's file parsers, which is about the last thing you want open to the internet. Claude listed the endpoint names from the actual binary, and nginx now only lets the NAS itself reach any of them, under both prefixes. A retest from outside, including creative spellings like `//cool/convert-to` and `%63onvert-to`, gets a 403 every time.

**The admin console was on.** Collabora ships with its web admin console enabled. I never set an admin password, so it was most likely just a login prompt with nothing behind it, but a login prompt on the internet for something I don't use is still one too many. It's now switched off, and blocked in nginx for good measure.

**Documents could reach into my home network.** A document can pull data from other servers: a `=WEBSERVICE()` formula, a linked image, a reference to a cell in another file. Collabora's default list of allowed servers includes localhost and every private network range, so anyone editing a document could make the NAS fetch from Grafana, the DNS blocker's controls, or any device on my LAN. The list now holds a single name that never resolves, and a firewall rule only lets Collabora open connections to nginx on the NAS itself.

**Collabora had no sandbox.** `systemd-analyze security` rated it 9.2 out of 10, "UNSAFE", for the service that parses documents from the internet. It now gets the usual systemd restrictions: a read-only system, no access to home folders, no new privileges, and the network limited to loopback. That brings it down to 6.0, "MEDIUM". It can't go much lower: Collabora builds its own jail for every document and needs some of the same kernel features to do it, so those stay allowed.

### Partly fixed

**Callbacks into Nextcloud.** When you edit a document, Collabora calls back into Nextcloud to fetch and save the file. Nextcloud can check two things on those calls: that they come from an allowed address, and that they carry Collabora's signature. The address list was empty, which means "everyone", and the signature never happens: Collabora looks for its signing key inside its own read-only Nix package, fails, and logs it on every start. That left the document's access token as the only protection, and the browser holds that token too.
Collabora reaches Nextcloud over loopback, so the allowlist is now just `127.0.0.1` and `::1`. That stops someone with a stolen token from calling Nextcloud's file API directly, but they can still open the same document through Collabora itself, which is the normal path. The real fix is the signing key, and that has to happen in the NixOS package, because the key's location is compiled into Collabora.


While I was at it, the Nextcloud side of the Collabora settings moved from the admin page into the NixOS config, so they come back at every deploy instead of living only in the database.

### Check your own

None of this was exotic: each problem was a default, or one `location /` away from it. If you run Collabora behind a reverse proxy, two quick checks:

- Send a `POST` to `/lool/convert-to/pdf` from outside your network. It should be refused.
- Look at `net.lok_allow` in your `coolwsd.xml`. If it still lists the private ranges, your documents can reach your LAN.

Hopefully I won't get hacked.


## Where things stand

- `cloud.acelpb.com` runs from the basement, over IPv4 and IPv6, with a certificate from Let's Encrypt.
- Same apps, same accounts, same files. Nobody had to reconnect anything.
- Collabora runs natively on the NAS, sandboxed, with its conversion endpoints and admin console closed to the internet and no way into the LAN.
- On the VPS, Nextcloud and Collabora are switched off. The old data stays there for a while, just in case.


## What's next

**Chapter 3: DNS that stays put.** Everything works fine, but one of the caveats of running on a domestic internet connection from Proximus is the dynamic IP. If I'm really desperate: 
 
![Proximus price list: Fixed IP Option, €36.30 per month](../../assets/fixed_ip.png)

36,3€/month would destroy my business case. Remember, I'm trying to get rid of 44,13€ per month. I'm not counting my internet connection, since I pay for it either way, but a fixed IP would change a 14-month payback to 79 months. Almost seven years. Not quite a steal anymore.
So the IP stays dynamic, and Chapter 3 is about living with it.


**One login for everything.** Right now every service has its own accounts: Nextcloud, Jellyfin, Grafana. Next up is [LLDAP](https://github.com/lldap/lldap) as the address book (users and groups: family, friends, and the Dynamobile folks) and [Authelia](https://www.authelia.com) as the front desk: one login page with two-factor authentication, in front of Grafana and the other browser-only pages, and single sign-on for Nextcloud. Jellyfin will check passwords against LLDAP directly, because my TV can't do a web login. Both have native NixOS modules.

**Collabora's signing key.** Collabora still can't sign its calls into Nextcloud, because it looks for its key inside its own read-only package. That needs fixing in the NixOS package itself, so the plan is to open an issue in nixpkgs, and a pull request if I can find a clean way to do it.

And then the boring but essential part: snapshots and an off-site copy. Everything is home now, which also means everything is in one place.

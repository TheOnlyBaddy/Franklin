# Error codes

Made from `bot/utils/error_codes.py`. Don't edit it here: change that file, then run `python bot/utils/error_codes.py`.

When something fails, Franklin and the website show a code, a short message and a reference such as `4F7A2C`.
Search `architect.log` for the reference to see what happened. Codes that end in 0 mean something unexpected.

A code is never reused or renumbered.

| Severity | Meaning |
|---|---|
| critical | Franklin or the website can't run |
| high | something people use doesn't work until it is fixed |
| medium | one action failed, the rest goes on |
| low | nothing is broken, the person can solve it |

## BOT: Franklin

### General

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `BOT-100` | Something unexpected went wrong. | An error that no other code covers, often a mistake in the code | Search architect.log for the reference. The lines below it hold the details | medium |
| `BOT-101` | Some work did not stop in time. | A background task ignored the stop signal | Nothing, if Franklin stopped anyway. Otherwise end the process by hand | low |

### Database

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `BOT-110` | The database gave an unexpected error. | The database refused or could not run a request | Search architect.log for the reference. The lines below it hold the details | high |
| `BOT-111` | The database can't be reached right now. Please try again in a few minutes. | The database is off, too busy, or the network between the host and it is down | Check the database provider's status page and DATABASE_URL on the host | high |
| `BOT-112` | The database isn't connected yet. Please try again in a minute. | Franklin is still starting, or could not connect when it started | Wait a minute. If it stays, look for BOT-111 near the start of the log and restart | high |
| `BOT-113` | This could not be saved. | The value is too large, already exists, or breaks a rule of the table | Search architect.log for the reference. The lines below it hold the details | medium |

### Discord

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `BOT-120` | Discord gave an unexpected error. | Discord answered with an error that has no code of its own here | Search architect.log for the reference. The lines below it hold the details | medium |
| `BOT-121` | Discord did not allow this. Franklin may miss a permission, or his role is too low. | A missing permission, a role above Franklin's, or a member who has direct messages closed | Check Franklin's permissions in that channel and move his role up in Server Settings, Roles | medium |
| `BOT-122` | This no longer exists on Discord. | The message, channel, role or member was deleted or left | Nothing. If it is a channel or role from the settings, update its ID | low |
| `BOT-123` | Discord is having trouble. Please try again in a few minutes. | Discord itself failed | Check discordstatus.com and wait | medium |
| `BOT-124` | Discord asked Franklin to slow down. Please try again in a few minutes. | Too many requests in a short time, or a shared address that Discord limits | Wait. If it keeps happening, look for something that repeats in the log | medium |
| `BOT-125` | Discord refused this because a part is too long or not valid. | Text over a limit, a picture that isn't a web address, or an empty message | Use shorter text or another picture. Search architect.log for the reference. The lines below it hold the details | medium |
| `BOT-126` | The connection to Discord was lost. | The network or Discord dropped the connection | Nothing, Franklin connects again by himself | medium |
| `BOT-127` | This took too long to answer. Please try again. | Discord waits 3 seconds for an answer, or the other host already gave it | Try again. If it happens often, the host is overloaded | low |

### Permissions

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `BOT-130` | This command was refused. | A rule of the command said no, without a code of its own | Search architect.log for the reference. The lines below it hold the details | low |
| `BOT-131` | Your rank is not high enough for this. | The command is limited to certain staff ranks | Ask someone with the rank that the message names | low |
| `BOT-132` | This command does not work in this channel. | The command is limited to certain channels | Use the channel that the message names | low |
| `BOT-133` | This was used too often. Please wait a moment. | The command has a waiting time | Wait and try again | low |
| `BOT-134` | Franklin does not have the permission for this. | A permission is switched off for Franklin's role | Switch it on in Server Settings, Roles | medium |
| `BOT-135` | This only works inside the server. | The command was used in a direct message | Use it in the server | low |
| `BOT-136` | Franklin's role is too low for this. | The role to give or take is above Franklin's own role | Move Franklin's role up in Server Settings, Roles | medium |

### Music and voice

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `BOT-140` | Something went wrong with the sound. | An unexpected error while playing or speaking | Search architect.log for the reference. The lines below it hold the details | medium |
| `BOT-141` | This song could not be found or played. Try another name or link. | The song is private, blocked or gone, or the music site refused the host | Try another link. If all songs fail, update yt-dlp or cookies.txt on the host | medium |
| `BOT-142` | Franklin could not join the voice channel. | A missing Connect or Speak permission, a full channel, or a network that blocks voice | Check the channel's permissions, then the voice line near the start of the log | medium |
| `BOT-143` | The sound could not be played. | The song's address could not be reached from the host, or ffmpeg made no sound | Try again. If all songs are silent, check ffmpeg and the host's network | medium |
| `BOT-144` | The text could not be read out. | The speech service did not answer | Try again later, or choose another voice | medium |
| `BOT-145` | Voice can't work on this host. | A library that voice needs is missing | Install requirements.txt again on the host | high |
| `BOT-146` | The player is not connected to a voice channel. | It was stopped, or lost its connection | Start a song again | low |

### Files

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `BOT-150` | A file could not be used. | The disk is full or damaged, or the file is broken | Search architect.log for the reference. The lines below it hold the details | medium |
| `BOT-151` | A file is missing. | It was moved or deleted, or a program such as ffmpeg isn't installed | The log names the file. Get it back from the repository | high |
| `BOT-152` | A file can't be opened. | The host does not allow it, or another program is using it | Check the file's rights on the host | high |

### Network

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `BOT-160` | Another website gave an unexpected error. | The answer could not be used | Search architect.log for the reference. The lines below it hold the details | medium |
| `BOT-161` | Another website can't be reached right now. | The other website is down, or the host has no internet | Try again later. If everything fails, check the host's internet | medium |
| `BOT-162` | This took too long. Please try again. | The other side did not answer in time | Try again later | medium |
| `BOT-163` | The service gave no useful answer. Please try again later. | The service is overloaded, or limits how often it can be asked | Wait a few minutes | low |

### Start

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `BOT-170` | Franklin could not start or crashed. | An unexpected error in the main program | Search architect.log for the reference. The lines below it hold the details | critical |
| `BOT-171` | Franklin has no Discord token. | DISCORD_TOKEN is empty in .env | Fill it in and restart | critical |
| `BOT-172` | Discord refused Franklin's token. | The token was reset, or copied incompletely | Copy a new token from the Discord Developer Portal to .env and restart | critical |
| `BOT-173` | Franklin does not know his server. | GUILD_ID is empty in .env | Fill it in and restart | critical |
| `BOT-174` | The website's port is already in use. | Franklin is already running on this host | End the other process, then start again | critical |
| `BOT-175` | A part of Franklin could not be loaded. | A mistake in that part, or a missing package | The log names the part. Install requirements.txt again, then restart | high |
| `BOT-176` | The website could not start. | The port can't be used, or a page file is missing | Search architect.log for the reference. The lines below it hold the details | high |
| `BOT-177` | Franklin was not ready in time. | Discord is slow or can't be reached | Wait: he keeps trying. Check discordstatus.com | medium |

### Server setup

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `BOT-180` | Something on the server isn't set up for this. | A channel, role or message that Franklin needs could not be used | Search architect.log for the reference. The lines below it hold the details | medium |
| `BOT-181` | The role for this does not exist. | It was deleted or renamed | Create the role that the command needs, or update its ID | medium |
| `BOT-182` | The channel for this can't be found or used. | It was deleted or renamed, or its ID in .env is wrong | Create the channel or update its ID | medium |

## API: the backend

### General

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `API-200` | Something unexpected went wrong on the server. | An error that no other code covers | Search architect.log for the reference. The lines below it hold the details | medium |
| `API-201` | This could not be found. | The member or address does not exist | Check the address or the ID | low |
| `API-202` | The request was not valid. | A wrong ID, or a method that this address does not take | Reload the page and try again | low |
| `API-203` | Too many tries. Please wait a minute. | More sign-ins or reports in one minute than allowed | Wait a minute | low |
| `API-204` | This address only works on this computer. | Sign-in is off for local testing, so other addresses are refused | Open http://localhost:8000 | low |

### Database

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `API-210` | The data could not be loaded. | The database refused or could not run a request | Search architect.log for the reference. The lines below it hold the details | high |
| `API-211` | The database can't be reached right now. Please try again in a few minutes. | The database is off, too busy or can't be reached from the host | Check the database provider's status page and DATABASE_URL on the host | high |
| `API-212` | The database isn't connected yet. Please try again in a minute. | Franklin is still starting, or could not connect when he started | Wait a minute, then look for BOT-111 near the start of the log | high |
| `API-213` | The data took too long to load. Please try again. | The database or Discord was too slow | Try again. If it stays, check the database provider's status page | medium |

### Discord

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `API-220` | Discord gave an unexpected error. | Discord failed or refused while the page was being made | Search architect.log for the reference. The lines below it hold the details | medium |
| `API-221` | Franklin is not connected on this host right now. | He is stopped, starting, or on standby because the other host is active | Start Franklin, or open the website of the active host | medium |

### Sign-in

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `API-230` | The sign-in failed. | An unexpected step in the sign-in | Try again. Search architect.log for the reference. The lines below it hold the details | medium |
| `API-231` | You are not signed in. | The session ended or was never there | Sign in | low |
| `API-232` | This Discord account has no staff role. | The account isn't staff, or another account is signed in at Discord | Switch account in Discord, or ask for the role | low |
| `API-233` | The sign-in took too long or was opened twice. Please start again. | The sign-in page was open for too long, or cookies are blocked | Start again from the sign-in page and allow cookies | low |
| `API-234` | The sign-in was cancelled at Discord. | Cancel was pressed on Discord's page | Try again and choose Authorise | low |
| `API-235` | Discord did not answer the sign-in. Please try again. | Discord is slow or can't be reached from the host | Check discordstatus.com and try again | medium |
| `API-236` | Discord did not confirm the sign-in. | The sign-in code was old, or DASHBOARD_CLIENT_SECRET is wrong | Try again. If it always fails, check the DASHBOARD_ settings on the host | medium |
| `API-237` | Staff sign-in is not set up on this host. | One of the DASHBOARD_ settings is missing or not valid | The log names the setting when the website starts. Fill it in and restart | high |
| `API-238` | This request came from another website. | Another site tried to use the dashboard, or DASHBOARD_BASE_URL is wrong | Open the dashboard itself. If that fails, check DASHBOARD_BASE_URL | low |

### Files

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `API-240` | A file could not be read. | The disk or the file has a problem | Search architect.log for the reference. The lines below it hold the details | medium |
| `API-241` | The log could not be read. | architect.log is missing or locked | Check the file on the host | low |

## WEB: the pages and the browser

### General

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `WEB-300` | Something unexpected went wrong on this page. | A mistake in the page's script, or a browser add-on | Reload the page. The log has a line with the reference | medium |
| `WEB-301` | This page does not exist. | A wrong or old address | Go to /about | low |
| `WEB-302` | A file of this page is missing. | The website was copied incompletely | Get the files back from the repository and restart | high |

### Network

| Code | Message | Likely cause | What to do | Severity |
|---|---|---|---|---|
| `WEB-310` | The server gave an answer that this page can't read. | The tunnel or Vercel answered instead of Franklin | Try again. Check that the tunnel address in vercel.json is right | medium |
| `WEB-311` | The server can't be reached. Check your internet and try again. | No internet, or the tunnel or the host is off | Try again. If other sites work, check the host and the tunnel | medium |
| `WEB-312` | You could not be signed out. Please try again. | The server did not answer the sign-out | Try again, or close the browser | medium |

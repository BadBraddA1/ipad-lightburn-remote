# Guarded start

Plan for adding a real start button, an e-stop, and a shield that has to be closed, so a mark can be started without standing at the Mac.

The goal is a guarded activation: the operator is at the machine, the shield is shut, and a physical button starts that one side. The iPad keeps the name and the step. The beam is allowed by hardware.

Leaving the laser to run a queue with nobody there is out of this plan. A closed shield and an e-stop do not make an unattended fiber laser safe.

## What is true today

The iPad remote loads the job and clicks LightBurn **Start**. That click is the whole start path.

- The page has no login. Any device on the Wi-Fi can post Fire.
- Nothing reads a door, a shield, or an e-stop.
- If the iPad, the Mac, or LightBurn locks up after Start, the remote cannot drop the beam.
- LightBurn's Register outline is not a guard. It is a drawing, and it stays set not to cut.
- LightBurn REST has no fire endpoint. Keeping it that way is correct. REST must not become the enable.

Software can refuse to click Start. Only the laser source interlock can stop light that is already on.

## Rule for the build

The fiber source already has an interlock loop. Emission needs that loop closed, and it needs the controller gate. Put the e-stop and the shield in that loop, in series, and take out whatever jumper is there now.

Open the shield, press the e-stop, or break a wire, and the loop opens. The source cannot emit. LightBurn can still say Start. That is the point.

Do not look up a guessed pin and wire from this note. Read the interlock connector on the source that is actually in the machine, and the JCZ board manual, before anything is landed. The exact header is model-specific.

A USB relay that the Mac turns on is not this loop. The Mac is allowed to ask. It is not allowed to be the thing that keeps the beam off.

## Hardware

Build these in order. Each step is useful before the later ones exist.

### 1. E-stop

A latching red mushroom at the machine, where a hand already rests, with normally closed contacts. Twist or key to release.

Wire those contacts into the source interlock loop. Hitting it drops emission even if a job is mid-mark. Resetting it must not restart the job. The operator starts again on purpose.

### 2. Shield

A guard over the mark field that has to be closed before the loop can close. Use a switch that opens when the shield opens, in series with the e-stop.

The switch has to be hard to tape down and hard to fool with the shield cracked. A safety switch with a separate actuator on the shield is the right class of part. A loose plunger that can be pinched closed with a zip tie is not.

Opening the shield mid-mark opens the loop. The beam stops because the wire opened, not because the iPad noticed.

### 3. Safety relay

A two-channel safety relay (the common shop kind: Pilz, Banner, Schneider, or the equivalent already in the building) watches the e-stop and the shield.

- Both channels agree and the shield is shut and the e-stop is out: the relay output closes the source interlock.
- One channel disagrees, a wire breaks, or the reset has not been pressed: the output stays open.

Add a manual reset on the relay. Closing the shield must not re-arm the laser by itself.

A spare non-safety contact on that relay can tell the Mac "interlocks look closed." The Mac uses that to grey out Fire. The spare contact is a courtesy. The relay output in the interlock loop is the safety function.

### 4. Real buttons

A small box at the machine, not on the touchscreen:

| Control | Action |
| --- | --- |
| Start | Momentary. Asks for one mark of the side that is already loaded and framed. |
| Frame | Momentary. Red trace only. It cannot close the interlock. |
| E-stop | The mushroom from step 1. Not a button in the app. |

The iPad stays the queue: who is next, which side, flip the card. Fire on the glass becomes "ready for the box," or it goes away and Start on the box is the only start.

Start has to be a fresh press for each side. Holding it, or a stuck contact, must not chain the next person.

Two-hand start is optional. It matters if someone can reach the card while the shield is shut. If the shield actually keeps hands out, one Start on the box is enough.

## What the app would change

Do this after the relay is in the loop and a mark has been proven dead with the shield open and with the e-stop in. The software work is small next to that.

1. A local input on the Mac reads the relay's "closed and healthy" contact. USB GPIO is fine for this read. It is not fine as the thing that enables the source.
2. `go_next` refuses the Fire step unless that input is true at the moment of the press. The page shows why: shield open, e-stop, or no reply from the box.
3. A second input is the physical Start. The iPad Fire step only arms. The click of LightBurn **Start** happens when the box button is pressed and the relay is healthy.
4. If the courtesy contact opens during a mark, the server clicks LightBurn **Stop**. That is a backup. The beam should already be off because the interlock opened.
5. The server still never advances a person by itself. Side 2 Fire does not load the next card. The operator flips, checks the blank, frames, and presses Start again.
6. The page stays on the LAN with no password until the start no longer lives on the iPad. After Start moves to the box, the page is a display. Until then, Fire on the iPad stays a hole.

Frame can stay Option-R. It does not enable the source.

## Acceptance, before anyone calls it enough

On a scrap, with the real source, not a simulation:

- Shield open, press Start on the box and press Fire on the iPad. No mark.
- Shield closed, e-stop in, press Start. No mark.
- Shield closed, e-stop out, relay reset, frame, press Start once. One side marks.
- Open the shield in the middle of that mark. The beam stops before the shield is clear of the field.
- Hit the e-stop in the middle of a mark. The beam stops. Resetting the e-stop does not resume.
- Unplug the switch or the relay. No mark.
- One Start press marks one side. It does not load the next name and mark that too.

Until those pass, the iPad remote stays a supervised remote. Someone is at the machine, and the current rule stands: do not start a mark with nobody watching.

## Out of scope

- Running the staff list while the room is empty
- A software-only e-stop, including a red button that only clicks LightBurn Stop
- A jumper, a service mode, or a setting that closes the interlock from the Mac
- Using the camera or the red frame as proof the shield is shut
- Letting LightBurn REST start the job

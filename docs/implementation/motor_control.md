# Motor Control

Yak v1.0 uses dual motors for control, each of which is capable of forward and reverse thrust. These are set up in a parallel configuration to allow steering by applying differential thrust. Control of these motors is handled via an external pi pico microcontroller, which applies the duty cycle commanded by the jetson.

## Jetson

Motor duty cycles are supplied from the navigation controller which is described further in [docs/implementation/navigation_controller.md]. The commanded duty cycles are serialized via SLIP and passed over UART to the motor control pi pico.

## Motor Control Pi Pico

The Pi Pico runs its local control at 10 Hz. Every cycle it reads in data from its UART buffer and attempts to decode the traffic. If a command message is successfully decoded and its fields are valid, the pi pico updates its duty cycle setpoints and refereshes a software watchdog. If no valid commands are received by the pico within a configurable timeout, the software watchdog expires causing the pico to de-energize the motors. The pico sits in this state until a valid command is received.
Every cycle the pico reports its local telemetry, including the last valid command and the state of its watchdog.
TODO: Add a tie in for yamls (if i get there lol)

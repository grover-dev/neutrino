# Navigation Controller

## 1 Background

The navigation controller consumes information from multiple data sources, including sensors and operator commands. The key output from this controller are motor control commands which are used to control the motion of the vehicle. See [docs/implementation/motor_control.md] for more details.

## 2 Path Planning

At a high level, the vehicle path is a collection of GPS set points that the vehicle must traverse on its journey. The setpoints are not set by the vehicle, they come from operators on the mainland. The key function of the navigation controller is to steer the vehicle such that it follows these setpoints to the best of its ability given the circumstances of the vehicle.

### 2.1 Setpoints

Setpoints are planned with the oversight of human operators, it is up to the vehicle to execute them. Each setpoint is a GPS coordinate with some associated completion criteria. The criteria is evaluated by the navigation controller to determine when to move onto the next setpoint. Setpoints can also have entry/completion actions associated with them, which the vehicle will execute.

#### 2.1.1 Completion Criteria

Full completion criteria is **TBD**. Some options are:

- Vehicle passes within X nautical miles of the setpoint
- Vehicle is further east/west/north/south/... than the setpoint
  - Ex: Vehicle moved past a setpoint on an eastern route but failed to hit it exactly due to ocean currents
  - Need to figure out how to do tihs... wouldn't want to keep heading to a setpoint if the current is bad and is drifting us past it anyway, perhaps this suggests that setpoints can be two-dimensional (ex: a target line, i.e. a range of setpoints? maybe this is too complicated...)

#### 2.1.2 Entry/Completion Action

The vehicle shall operate nominally autonomously, but certain setpoints may require human intervention when hit. For these, the vehicle can be commanded to:

- Idle until a human operator sends a command to exit the state
- Hold a position until a human operator sends a command to exit the state (**TBD**, can also command it to remain in the state for some duration)
- **TBD** Execute some predeterminned manuever on loop, ex: go in a circle? unclear if this is needed

### 2.2 Obstacle Avoidance

It is a key requirement of the vehicle mission that we do not cause damage external parties. Due to the structure of the vehicle, it sits very close to the water line, which makes it hard to recognize from afar. The vehicle shall therefore be equiped with devices that can signal other vessels and determine where other vessels are.

#### 2.2.1 Obstacle Types

Our mission profile includes a limited amount of obstacles that we realistically expect to encounter. The vehicle is assumed to operate for most of its life in deep waters with minimal marine traffic around it. Mission planners are expected to devise routes with minimal traffic to reduce probability of collision. It is only during deployment and recovery that the vehicle enters congested waters. To reduce risk to life and property, stationary and moving marine traffic are the primary obstacles during all operations. Additionally, certain high risk zones that may be devoid of traffic but nevertheless present some unacceptable risk to the vehicle shall be specified as keep out zone by operators. These include: sovereign territories of nations that are not the US, protected habitats, regions with dangerous ocean conditions, etc. These regions will be stored on the vehicle for use

#### 2.2.2 Alerting Others

FIXME: This may be more appropriate in a different doc? TBD
The vehicle shall be capable of signaling location to others using standard naval systems. These are a mix of passive and active devices. Per the COLREGs, the vehicle is equipped with lights to make the vehicle recognizable in the dark.

Active systems may include:

- AIS
  - Standard on all law abiding vessels, especially large commercial boats, TBD if these will be able to see us over the horizon (I think this should be fine?)
- Horn (TBD)
  - Wouldn't want this blaring the entire time we're sailing, but could be good to have when performing close quarter collision avoidance manuevers. **TBD**, need to double check what COLREGs say

#### 2.2.2 Obstacle Recognition

How we recognize obstacles depends on the sensor suite present on the vehicle. Options are:

- AIS, see above section
- Radar (TBD)
  - Our low profile gives a very short horizon, so the utility is TBD. Would be a back up to detect vessels like illegal fishing boats.
- Video (TBD)
  - The vehicle will be equipped with several cameras whose data streams can be used to detect obstacles
- Acoustic (TBD)
  - Microphone array may be able to pick up sounds from people/boats that may not show up in other systems, would be a back up. Microphones may be present anyway as part of the video pacakge

#### 2.2.3 Path Generation

#### 2.2.4 Path Execution

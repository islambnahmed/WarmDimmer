"""What every platform module shares."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Monitor:
    device: str            # stable id: \\\\.\\DISPLAY1, eDP-1, a CGDirectDisplayID
    rect: tuple            # (x, y, w, h) in the coordinates Tk uses
    primary: bool
    number: str = "1"      # what the user sees: "1", or a connector name

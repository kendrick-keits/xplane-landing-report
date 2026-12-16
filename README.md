# Landing Report for X-Plane 12

Pops up a card after each touchdown with a grade, landing rate, peak G, bounces, speed, pitch, bank and crab angle. Limits change with the aircraft you are flying.

**Status:** 0.1.1, working in X-Plane 12.4.4 on Windows with XPPython3 4.8.0.

## Install

1. Install [XPPython3](https://xppython3.readthedocs.io/en/latest/usage/installation_plugin.html) into `X-Plane 12/Resources/plugins`.
2. Start X-Plane once and load any aircraft.
3. Copy `PI_LandingReport.py` into `X-Plane 12/Resources/plugins/PythonPlugins`.
4. Restart X-Plane.

Open the last report from **Plugins > Show Last Landing Report**, or bind `landing_report/show_last` to a key. Every landing is also saved to `X-Plane 12/Output/landing_log.csv`.

If nothing appears, check the XPPython3 lines in `X-Plane 12/Log.txt`.

## How grades work

An F means the descent rate went past what the landing gear is designed for:

| Aircraft | Limit | Basis |
|---|---|---|
| Airliner, regional, business | 600 fpm | 14 CFR 25.473 |
| Light aircraft | 420 to 600 fpm, from weight and wing area | 14 CFR 23.473 (pre-2017) |
| Helicopter | 501 fpm | 14 CFR 27.725 (13 inch drop) |
| Glider | 348 fpm | CS 22.473 |
| Land-based military | 600 fpm | 10 ft/s, assumed |
| Carrier jet | 1,473 fpm | US Navy design figure, secondhand |

An A means at or below the average real touchdown for the A320 and 737 families, taken secondhand from FAA camera surveys. Other types use 20% of the limit. The B and C lines are 40% and 60% of the limit.

Peak G counts only where a limit for the type is known. A bounce costs one grade.

Wing areas in `WING_AREA` were entered from general knowledge and should be checked against each aircraft's handbook.

## Settings

Edit the top of `PI_LandingReport.py`. `UI_SCALE` makes the card bigger and `SHOW_SECONDS` sets how long it stays up.

## Releasing a version

1. Update `__version__` in `PI_LandingReport.py`.
2. Add the changes to `CHANGELOG.md`.
3. Commit, then tag and push:

```
git tag -a v0.2.0 -m "v0.2.0"
git push origin main --tags
```

"""0.74.26 (the maintainer 2026-11-02: "every addon visible in the Addons tab - click to install the free ones, buy the paid
ones"): the whole catalog of docs/MODULAR_BASE.md "The addon catalog", in the order the tab shows it.

kind: "free" / "paid". ready: True = installable now (the free addons of free_addons.py); False = coming (the free ones
not split out yet, every paid one until the shop exists - "Buy" waits). Prices are not set yet."""
from __future__ import annotations

CATALOG = (
    # 0.74.26 (docs/FRAMEWORK.md; the maintainer 2026-11-03: "everything an addon - take out what you don't want"): the
    # Framework's own free addons (modules.py removable) - on by default, switched off / on here (the next start)
    {"id": "weather", "kind": "free", "ready": True, "glyph": "W", "module": True, "name": "Live weather & map",
     "by": "ATS Trucker Life", "description": "The real weather where you drive, in the app's map and in the game's sky: "
                                              "radar, clouds, wind, temperature and the weather alerts."},
    {"id": "radio", "kind": "free", "ready": True, "glyph": "R", "module": True, "name": "Local radio",
     "by": "ATS Trucker Life", "description": "Real local stations that change with the region you drive through, "
                                              "with the dial on the radial and the keys."},
    {"id": "walk", "kind": "free", "ready": True, "glyph": "F", "module": True, "name": "Walking on foot",
     "by": "ATS Trucker Life", "description": "Open the door, get out and walk around the truck; get up from the seat "
                                              "and sit down again in the cab."},
    {"id": "phone", "kind": "free", "ready": True, "glyph": "P", "module": True, "name": "Phone",
     "by": "ATS Trucker Life", "description": "The phone in the cab: the home page, the map with the app's layers and "
                                              "the short notes from the tachograph, the weather and the regions."},
    {"id": "tacho", "kind": "free", "ready": True, "glyph": "T", "module": True, "name": "Tachograph",
     "by": "ATS Trucker Life", "description": "The hours of service spoken in the cab: the breaks and the day's end "
                                              "coming, speeding and the speed limit, in a recorded voice."},
    {"id": "gamesettings", "kind": "free", "ready": True, "glyph": "G", "module": True, "name": "Realistic game settings",
     "by": "ATS Trucker Life", "description": "The game's realism settings the way Trucker Life is tuned for, once "
                                              "per profile; what you change afterwards stays."},
    # 2026-11-04: out of the Framework - the QoL addon (qol_ui.py)
    {"id": "qol", "kind": "free", "ready": True, "glyph": "Q", "module": True, "name": "Quality of Life",
     "by": "ATS Trucker Life", "description": "Small fixes that change nothing in the gameplay but bother you: the "
                                              "game's own pop-ups switched off, a closed window that stops your head "
                                              "when you look over your shoulder. Each fix has its own switch."},
    {"id": "openworld", "kind": "free", "ready": True, "glyph": "O", "module": True, "name": "Open world",
     "by": "ATS Trucker Life", "description": "Every city and truck dealer open from the start: buy a garage or a truck "
                                              "wherever you want. Roads and viewpoints stay yours to discover."},
    # FW-06 (audit 2026-11-03): the physics module (modules.py "physics", PhysicsMixin) has its own on / off row; the
    # "Brakes & weight" row below is the game mod it builds, which needs it
    # 0.76.1 (the maintainer): ONE row - the module's switch also puts its brakes mod in the game or takes it out
    {"id": "physics", "kind": "free", "ready": True, "glyph": "B", "module": True, "name": "Brakes & weight",
     "by": "ATS Trucker Life", "description": "Brakes that feel the weight and fade on long descents, built on the "
                                              "physics you already use (a physics mod or the game's): everything else "
                                              "stays as it is. Switched off, its mod leaves the game and the game's "
                                              "physics are left alone."},
    # free, installable now (free_addons.FREE)
    {"id": "tire_wear", "kind": "free", "ready": True, "glyph": "T"},
    {"id": "truck_dirt", "kind": "free", "ready": True, "glyph": "D"},
    {"id": "motioncab", "kind": "free", "ready": True, "glyph": "M"},
    # free, coming
    {"id": "economy", "kind": "free", "ready": True, "glyph": "$", "module": True, "name": "Real Economy", "by": "ATS Trucker Life",
     "description": "Live diesel prices, the pump, insurance, loyalty cards, the ledger and the driver record, the bank, "
                    "the load market and the economy mod."},
    {"id": "hours", "kind": "free", "ready": True, "glyph": "H", "module": True, "name": "Hours & Logbook", "by": "ATS Trucker Life",
     # 2026-11-04 (the maintainer): the record is free, what the law does with it is Law & Road (paid)
     "description": "Your logbook: off duty, sleeper, driving, on duty, with the real US clocks (11 h driving, the "
                    "14 h window, the 30 min break, 70 h in 8 days) and a warning before you run out. Dock waits too."},
    {"id": "visuals", "kind": "free", "ready": True, "glyph": "L", "module": True, "name": "Light & visuals",
     "by": "ATS Trucker Life + Barbatos (MIT), NiceGuy (CC0)",
     "description": "Ambient occlusion, global illumination, reflections and volumetric fog through ReShade, in three "
                    "levels (Low / Medium / High) - no TAA and no motion blur, so no ghosting. Downloaded from the "
                    "shaders' authors; switched on in Settings > Light & visuals."},
    {"id": "skies", "kind": "free", "ready": True, "glyph": "S", "module": True, "name": "Skies & tornadoes", "by": "ATS Trucker Life",
     "description": "Storm skies and tornadoes while a real storm or tornado warning lasts where you drive (a 76 MB "
                    "download with the update, once)."},
    {"id": "sleep", "kind": "free", "ready": True, "glyph": "Z", "module": True, "name": "Sleep anywhere", "by": "ATS Trucker Life",
     "description": "Sleep in the cab wherever you stop, with the hours dial."},
    {"id": "game_mods", "kind": "free", "ready": True, "glyph": "M", "module": True, "name": "Game mods", "by": "ATS Trucker Life",
     "description": "Rain, truck stops, traffic and light - generated on your PC on top of the mods you already use."},
    {"id": "save_editor", "kind": "free", "ready": True, "glyph": "E", "module": True, "name": "Save editor & new profile",
     "by": "ATS Trucker Life", "description": "Start the game from the app, and carry your keys, graphics settings and "
                                             "mod order to a new profile. Editing the save's money and XP comes later."},
    # 0.76.1: "ready" False = not on sale (the server says not_on_sale; the app shows "Buy · soon"). 0.78.4: on sale -
    # Polar PRODUCTION, 5 USD each; Buy makes the app's own checkout, so "buy" (a link) stays empty.
    # paid, coming (the shop and the licences first). 2026-11-03 (the maintainer: "once released, the paid ones first, bigger
    # than the free ones, and very detailed"): "features" = what you get, listed on the paid addon's big card - CHECK
    # every line against what has passed the maintainer's in-game test before the shop opens
    {"id": "needs", "kind": "paid", "ready": True,    # 0.78.4: on sale - Polar production, 5 USD
     "buy": "", "glyph": "N", "name": "Driver's needs & Cab life", "by": "ATS Trucker Life",
     "description": "Hunger, thirst, fatigue and what the driver says about them, the inventory, the truck-stop shop, "
                    "the cab kitchen, supplies and the driver's condition.",
     "features": ["Hunger, thirst and fatigue that rise with the hours you drive and fall when you eat, drink and sleep",
                  "The driver speaks about how he feels, in a recorded voice, never the same line twice in a row",
                  "An inventory in the cab: what you bought, what is in the fridge, what is left",
                  "Walk into the truck-stop shop and buy food, drinks and supplies, paid from your game money",
                  "The cab kitchen: the fridge and the microwave, the couch and the bunk",
                  "The driver's condition: a bad night's sleep or a long shift show the next day"]},
    {"id": "mechanical", "kind": "paid", "ready": True,    # 0.78.4: on sale - Polar production, 5 USD
     "buy": "", "glyph": "W", "name": "Mechanical problems", "by": "ATS Trucker Life",
     "description": "Flat tyres and the spare, wear and the workshop, engine smoke, grip and the pre-trip walk-around.",
     "features": ["Flat tyres that happen on the road: you feel the pull, hear it, and change the spare yourself",
                  "Wear on the tyres and the brakes, repaired at a service, paid from your game money",
                  "Engine smoke that tells you something is wrong before it breaks",
                  "Grip that changes with rain, snow and ice",
                  "The pre-trip walk-around: check each tyre, the lights and the coupling, and remember what you saw"]},
    {"id": "cb", "kind": "paid", "ready": True,    # 0.78.4: on sale - Polar production, 5 USD
     "buy": "", "glyph": "C", "name": "CB Radio", "by": "ATS Trucker Life",
     "description": "The CB with its voices, road rage and the weather reports from other drivers.",
     "features": ["Other drivers on the CB, in recorded voices, talking about the road you are on",
                  "Report police, accidents, roadwork, traffic and debris with one key, and hear the answers",
                  "Weather reports from drivers ahead, from the real weather where you drive",
                  "Road rage when you cut someone off or drive badly",
                  "Switch the CB on and off in the cab"]},
    {"id": "law", "kind": "paid", "ready": True,    # 0.78.4: on sale - Polar production, 5 USD
     "buy": "", "glyph": "P", "name": "Law & Road", "by": "ATS Trucker Life",
     "description": "Police stops and the knock at the window, roadside inspections that check your logbook, the "
                    "scales, overweight, full parking lots and fines.",
     "features": ["Police stops, with the knock at the window when you are parked",
                  "Roadside inspections that look at your truck, your load and your logbook (Hours & Logbook)",
                  "Out of service when your hours are over, fines for breaking them",
                  "Weigh stations and the scales: overweight costs you",
                  "Full parking lots, and where you may and may not stop",
                  "A driver record that remembers what you did"]},
    # 2026-11-03: the licence test (services/licence-worker, Polar SANDBOX - no real money): shown in the dev app only.
    # "buy" = the addon's Polar checkout link; a paid addon is "ready" once its package is in the Worker's store
    {"id": "test_addon", "kind": "paid", "ready": True, "test": True, "glyph": "T", "name": "Licence test addon",
     "by": "ATS Trucker Life", "description": "Tests the paid-addon path end to end: buy it in Polar's sandbox (test card, "
                                              "no real money), type the key, and the app activates it on this PC, "
                                              "downloads it and installs it.",
     "buy": "https://sandbox-api.polar.sh/v1/checkout-links/polar_cl_oPnhMXrdi2moijLiSDqHxkmAiivLURWl4zFSy37MqBR/redirect"},
)

# 0.74.26 (the maintainer 2026-11-03: "each addon with its dependencies, or what you get if you switch on x+y+z - we know what
# works together, the players don't"): an addon that cannot work without others (none today - each one works alone),
# and what two or more give together. Shown on each addon and in "Better together" on the Addons tab.
REQUIRES: dict = {}
COMBOS = (
    {"with": ("phone", "weather"),
     "gives": "The phone's map shows the radar, the clouds, the temperature, the wind and the weather alerts where you "
              "drive, and a weather alert pops up on the phone."},
    {"with": ("phone", "radio"),
     "gives": "The station you tune in shows on the phone for a moment."},
    {"with": ("phone", "tacho"),
     "gives": "The phone's hours button says what is left of your day, in the tachograph's voice."},
    {"with": ("walk", "motioncab"),
     "gives": "In the cab too: look right and Get up, walk to the bunk, Sit down again. Without MotionCab you get out "
              "of the truck and walk around it."},
    {"with": ("physics", "gamesettings"),
     "gives": "The brakes are tuned for the braking intensity the realistic settings give the game."},
    {"with": ("weather", "truck_dirt"),
     "gives": "The real rain where you drive reaches the game, and the rain washes the dirt off the truck."},
    {"with": ("hours", "law"),
     "gives": "A roadside inspection reads your logbook: hours over the limit put you out of service and cost a fine."},
)

# 2026-11-03 (the maintainer: "every addon built on documented real-life research should say so - why, where the numbers come
# from"): shown on the addon as "Based on real life". Only what the addon really uses (each source is named in its
# code or data); an addon tuned by testing has no entry. A source opens in the browser (addons_ui "source").
BASIS: dict = {
    "weather": {
        "why": "The weather where you drive is the real one: the live forecast and alerts at the truck's real place, "
               "and when live is off, each region's real climate for the month - nothing made up.",
        "sources": (
            ("MET Norway Locationforecast 2.0 - the live weather (Based on data from MET Norway)",
             "https://api.met.no/weatherapi/locationforecast/2.0/documentation"),
            ("US National Weather Service - official alerts and measured wind",
             "https://www.weather.gov/documentation/services-web-api"),
            ("NOAA GFS through PacIOOS ERDDAP - the wind and temperature map",
             "https://pae-paha.pacioos.hawaii.edu/erddap/griddap/ncep_global.html"),
            ("NOAA NCEI U.S. Climate Normals 1991-2020 - the climate per region and month",
             "https://www.ncei.noaa.gov/products/land-based-station/us-climate-normals"),
            ("Environment Canada Climate Normals 1991-2020 - the same for Canada",
             "https://climate.weather.gc.ca/climate_normals/"),
            ("RainViewer - the radar", "https://www.rainviewer.com/api.html"),
            ("NASA GIBS (GOES infrared) - the clouds", "https://nasa-gibs.github.io/gibs-api-docs/"),
        )},
    "radio": {
        "why": "Real stations, on their real frequencies, heard where their transmitters really reach.",
        "sources": (
            ("FCC CDBS and public files - US stations, frequencies, transmitters and coverage",
             "https://www.fcc.gov/media/radio/cdbs-database-public-files"),
            ("ISED Canada broadcasting data - the Canadian stations", ""),
            ("Radio Browser - the stations' public streams", "https://www.radio-browser.info"),
        )},
    "economy": {
        "why": "Diesel costs what it costs this week in that region of the USA; loads and pay follow the real freight "
               "market; used trucks are priced and worn like the real Class 8 market.",
        "sources": (
            ("US EIA - weekly retail diesel prices by region", "https://www.eia.gov/petroleum/gasdiesel/"),
            ("DAT - truckload volumes and rates (freight market)",
             "https://s24.q4cdn.com/538403808/files/doc_news/DAT-Truckload-volumes-and-rates-diverged-in-August-2024.pdf"),
            ("Arrive Logistics - freight market update", "https://www.arrivelogistics.com/insights/freight-market-update-february-2025/"),
            ("Schneider, Penske, Ryder - the used Class 8 truck market", "https://schneider.com/used-equipment"),
        )},
    "hours": {
        "why": "Waiting at the dock is as long as drivers really wait: the share of stops over two hours, detention, "
               "the facilities' real opening hours.",
        "sources": (
            ("ATRI - detention at shipper and receiver facilities (2024)", "https://trid.trb.org/View/2427471"),
            ("US DOT Office of Inspector General - driver detention (2018)", "https://www1.oig.dot.gov/library-item/36237"),
            ("OOIDA - Detention Time Survey (2021)",
             "https://www.ooida.com/wp-content/uploads/2022/04/2021-Detention-Time-Survey.pdf"),
            ("FMCSA Hours of Service - 49 CFR Part 395",
             "https://www.ecfr.gov/current/title-49/subtitle-B/chapter-III/subchapter-B/part-395"),
        )},
    "game_mods": {
        "why": "The traffic follows how North American roads really fill and empty through the day and the week, and "
               "where freight jams up.",
        "sources": (
            ("FHWA - Traffic Monitoring Guide", "https://www.fhwa.dot.gov/policyinformation/tmguide/tmg_2022/traffic-data-methodologies.cfm"),
            ("FHWA - Our Nation's Highways, travel", "https://www.fhwa.dot.gov/policyinformation/pubs/our_nations_highways_2026/travel.cfm"),
            ("FHWA - Freight bottlenecks", "https://www.fhwa.dot.gov/policy/otps/bottlenecks/execsum.cfm"),
            ("British Columbia - Traffic Data Program", "https://www.th.gov.bc.ca/trafficData/"),
        )},
    "needs": {
        "why": "Hunger, thirst, fatigue and the aches follow what long-haul drivers report and what health agencies "
               "measure - how they sleep in the cab, sitting for hours, caffeine.",
        "sources": (
            ("Truck driver rest locations and sleep quality (PMC)", "https://pmc.ncbi.nlm.nih.gov/articles/PMC9153978/"),
            ("Canada.ca - Aches and Pains, long-haul truck driving",
             "https://www.canada.ca/en/employment-social-development/services/health-safety/reports/long-haul.html"),
            ("NIOSH - health risks from sedentary work", "https://www.cdc.gov/niosh/docs/wp-solutions/2017-131/pdfs/2017-131.pdf"),
            ("Applied Ergonomics - breaks and driving comfort", "https://doi.org/10.1016/j.apergo.2017.05.008"),
            ("FDA - caffeine and your body",
             "https://www.fda.gov/food/buy-store-serve-safe-food/food-additives-and-gras/caffeine-and-your-body"),
        )},
    "mechanical": {
        "why": "Parts wear out on the mileage and hours the makers publish, and road damage happens where and as "
               "often as the road agencies record it.",
        "sources": (
            ("Kenworth / PACCAR MX-13 - engine specification and service life",
             "https://www.kenworth.com/media/1lnlgbqv/mx13-engine-brochure-2021.pdf"),
            ("Volvo VHD - brochure (service data)",
             "https://www.volvotrucks.us/media/vtna/files/shared/trucks/brochures/3926vhdbrochure832.pdf"),
            ("SCS modding documentation - what the game's own wear is", "https://modding.scssoft.com/wiki/Documentation/Engine/SDK/Telemetry"),
        )},
    "law": {
        "why": "Weigh stations open on the hours the states publish, and an inspection, a scale stop and a pass-through "
               "are kept apart as in reality.",
        "sources": (
            ("California Highway Patrol - San Onofre commercial vehicle facility hours",
             "https://www.chp.ca.gov/find-an-office/border-division/651-san-onofre-commercial-vehicle-enforcement-facility/"),
            ("New Mexico DOT - ports of entry", "https://www.dot.nm.gov/planning-research-multimodal-and-safety/modal/ports-of-entry/"),
            ("Washington State - weigh station study (2016)",
             "https://leg.wa.gov/media/enmoa5kq/finalreportweighstationstudy_january2016.pdf"),
            ("FMCSA Hours of Service - 49 CFR Part 395",
             "https://www.ecfr.gov/current/title-49/subtitle-B/chapter-III/subchapter-B/part-395"),
        )},
    "tacho": {
        "why": "The hours are the law's: in the USA 11 hours of driving after 10 hours off, 70 hours in 8 days and a "
               "34-hour restart; in Europe 9 hours a day, 56 a week, 90 in two weeks, 11 hours of daily rest and 45 "
               "of weekly rest. Not modelled yet: the US 14-hour window and the 30-minute break.",
        "sources": (
            ("FMCSA Hours of Service - 49 CFR Part 395 (USA)",
             "https://www.ecfr.gov/current/title-49/subtitle-B/chapter-III/subchapter-B/part-395"),
            ("Regulation (EC) No 561/2006 - driving times and rest (EU)",
             "https://eur-lex.europa.eu/eli/reg/2006/561/oj"),
        )},
}

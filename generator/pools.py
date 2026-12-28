"""Static name/place/word pools for the Battleworld content generator. All data is generic."""

FIRST_F = """Mary Patricia Jennifer Linda Elizabeth Barbara Susan Jessica Sarah Karen Lisa Nancy Betty Sandra Margaret
Ashley Kimberly Emily Donna Michelle Carol Amanda Melissa Deborah Stephanie Rebecca Sharon Laura Cynthia Dorothy Amy
Kathleen Angela Shirley Emma Brenda Pamela Nicole Anna Samantha Katherine Christine Debra Rachel Carolyn Janet Maria
Olivia Heather Helen Catherine Diane Julie Victoria Joyce Lauren Kelly Christina Ruth Joan Virginia Judith Evelyn
Hannah Andrea Megan Cheryl Jacqueline Madison Teresa Abigail Sophia Martha Sara Gloria Janice Kathryn Ann Isabella
Judy Charlotte Julia Grace Amber Alice Jean Denise Frances Danielle Marilyn Natalie Beverly Diana Brittany Theresa
Kayla Alexis Priya Aisha Mei Yuki Fatima Leila Ana Lucia Carmen Rosa Gabriela Valentina Imani Nia Zoe Chloe
Naomi Ingrid Simone Tamara Renee Monique Bianca Elena Nadia Sunita Anjali Hye-jin Thuy Linh""".split()

FIRST_M = """James Robert John Michael David William Richard Joseph Thomas Christopher Charles Daniel Matthew Anthony
Mark Donald Steven Andrew Paul Joshua Kenneth Kevin Brian George Timothy Ronald Jason Edward Jeffrey Ryan Jacob
Gary Nicholas Eric Jonathan Stephen Larry Justin Scott Brandon Benjamin Samuel Gregory Alexander Patrick Frank
Raymond Jack Dennis Jerry Tyler Aaron Jose Adam Nathan Henry Zachary Douglas Peter Kyle Noah Ethan Jeremy Walter
Christian Keith Roger Terry Austin Sean Gerald Carl Harold Dylan Arthur Lawrence Jordan Jesse Bryan Billy Bruce
Gabriel Joe Logan Alan Juan Albert Willie Elijah Wayne Randy Vincent Mason Roy Ralph Bobby Russell Bradley Philip
Eugene Carlos Luis Miguel Diego Rafael Mateo Andre Darius Malik Jamal Tyrone Marcus Omar Tariq Hassan Raj Arjun
Vikram Sanjay Wei Jun Hiroshi Kenji Minh Tuan Dmitri Pavel Lars Erik Stefan Marco Luca Kwame Chidi Emeka""".split()

LAST = """Smith Johnson Williams Brown Jones Garcia Miller Davis Rodriguez Martinez Hernandez Lopez Gonzalez Wilson
Anderson Thomas Taylor Moore Jackson Martin Lee Perez Thompson White Harris Sanchez Clark Ramirez Lewis Robinson
Walker Young Allen King Wright Scott Torres Nguyen Hill Flores Green Adams Nelson Baker Hall Rivera Campbell
Mitchell Carter Roberts Gomez Phillips Evans Turner Diaz Parker Cruz Edwards Collins Reyes Stewart Morris Morales
Murphy Cook Rogers Gutierrez Ortiz Morgan Cooper Peterson Bailey Reed Kelly Howard Ramos Kim Cox Ward Richardson
Watson Brooks Chavez Wood James Bennett Gray Mendoza Ruiz Hughes Price Alvarez Castillo Sanders Patel Myers Long
Ross Foster Jimenez Powell Jenkins Perry Russell Sullivan Bell Coleman Butler Henderson Barnes Fisher Vasquez
Simmons Romero Jordan Patterson Alexander Hamilton Graham Reynolds Griffin Wallace Moreno West Cole Hayes Bryant
Herrera Gibson Ellis Tran Medina Aguilar Stevens Murray Ford Castro Marshall Owens Harrison Fernandez McDonald
Woods Washington Kennedy Wells Vargas Henry Chen Freeman Webb Tucker Guzman Burns Crawford Olson Simpson Porter
Hunter Gordon Mendez Silva Shaw Snyder Mason Dixon Munoz Hunt Hicks Holmes Palmer Wagner Black Robertson Boyd
Rose Stone Salazar Fox Warren Mills Meyer Rice Schmidt Garza Daniels Ferguson Nichols Stephens Soto Weaver Ryan
Gardner Payne Grant Dunn Kelley Spencer Hawkins Arnold Pierce Vazquez Hansen Peters Santos Hart Bradley Knight
Elliott Cunningham Duncan Armstrong Hudson Carroll Lane Riley Andrews Alvarado Ray Delgado Berry Perkins Hoffman
Johnston Matthews Pena Richards Contreras Willis Carpenter Lawrence Sandoval Guerrero George Chapman Rios Estrada
Ortega Watkins Greene Nunez Wheeler Valdez Harper Burke Larson Santiago Maldonado Morrison Franklin Carlson Austin
Dominguez Carr Lawson Jacobs OBrien Lynch Singh Vega Bishop Montgomery Oliver Jensen Harvey Williamson Gilbert
Dean Sims Espinoza Howell Li Wong Reid Hanson Le McCoy Garrett Burton Fuller Wang Weber Welch Rojas Lucas Marquez
Fields Park Yang Little Banks Padilla Day Walsh Bowman Schultz Luna Fowler Mejia Davidson Acosta Brewer May Holland
Juarez Newman Pearson Curtis Cortez Douglas Schneider Joseph Barrett Navarro Figueroa Keller Avila Wade Molina
Stanley Hopkins Campos Barnett Bates Chambers Caldwell Beck Lambert Miranda Byrd Craig Ayala Lowe Frazier Powers
Neal Leonard Gregory Carrillo Sutton Fleming Rhodes Shelton Schwartz Norris Jennings Watts Duran Walters Cohen
McDaniel Moran Parks Steele Vaughn Becker Holt DeLeon Barker Terry Hale Leon Hail Benson Haynes Horton Miles Lyons
Pham Graves Bush Thornton Wolfe Warner Cabrera McKinney Mann Zimmerman Dawson Lara Fletcher Page McCarthy Love
Okafor Adeyemi Mensah Nakamura Tanaka Sato Ivanov Petrov Kowalski Novak Haddad Rahman Chowdhury Iyer Reddy Kapoor
Desai Mehta Banerjee Lindqvist Andersson Nielsen Rossi Bianchi Moretti Dubois Laurent OConnor Fitzgerald""".split()

STREETS = """Main Oak Maple Cedar Elm Pine Walnut Washington Lake Hill Park Sunset Lincoln Jackson Church River
Spring Ridge Meadow Highland Forest Franklin Jefferson Adams Madison Chestnut Spruce Willow Birch Hickory Cherry
Dogwood Magnolia Sycamore Poplar Laurel Juniper Aspen Cypress Mill Bridge Canal Harbor Prospect Summit Valley
Orchard Garden Fairview Greenwood Brookside Clearview Lakeview Riverside Woodland Heritage Liberty Union Market
Commerce Colonial Kingston Windsor Cambridge Oxford Hampton Sheffield Carriage Stonegate Foxglove Hawthorne
Larkspur""".split() + ["Deer Run", "Timber Creek", "Shady Grove", "Rolling Hills", "Quail Hollow", "Whispering Pines"]
STREET_TYPES = ["St", "Ave", "Rd", "Dr", "Ln", "Blvd", "Ct", "Way", "Pl", "Pkwy", "Ter", "Cir"]

# (city, zip3 prefix) by state: used to place customers and satellite offices near the HQ.
CITIES = {
    "AL": [("Birmingham", "352"), ("Huntsville", "358"), ("Montgomery", "361"), ("Mobile", "366"), ("Tuscaloosa", "354")],
    "AZ": [("Phoenix", "850"), ("Tucson", "857"), ("Mesa", "852"), ("Scottsdale", "852"), ("Flagstaff", "860"), ("Tempe", "852")],
    "AR": [("Little Rock", "722"), ("Fayetteville", "727"), ("Fort Smith", "729"), ("Jonesboro", "724")],
    "CA": [("Sacramento", "958"), ("Fresno", "937"), ("San Diego", "921"), ("Oakland", "946"), ("Riverside", "925"), ("Bakersfield", "933"), ("Stockton", "952")],
    "CO": [("Denver", "802"), ("Colorado Springs", "809"), ("Fort Collins", "805"), ("Boulder", "803"), ("Pueblo", "810"), ("Greeley", "806")],
    "CT": [("Hartford", "061"), ("New Haven", "065"), ("Stamford", "069"), ("Waterbury", "067")],
    "FL": [("Tampa", "336"), ("Orlando", "328"), ("Jacksonville", "322"), ("Fort Myers", "339"), ("Tallahassee", "323"), ("Sarasota", "342")],
    "GA": [("Atlanta", "303"), ("Savannah", "314"), ("Augusta", "309"), ("Macon", "312"), ("Athens", "306"), ("Marietta", "300")],
    "ID": [("Boise", "837"), ("Twin Falls", "833"), ("Idaho Falls", "834"), ("Nampa", "836"), ("Pocatello", "832")],
    "IL": [("Chicago", "606"), ("Naperville", "605"), ("Rockford", "611"), ("Peoria", "616"), ("Springfield", "627"), ("Aurora", "605")],
    "IN": [("Indianapolis", "462"), ("Fort Wayne", "468"), ("Evansville", "477"), ("South Bend", "466"), ("Carmel", "460"), ("Bloomington", "474")],
    "IA": [("Des Moines", "503"), ("Cedar Rapids", "524"), ("Davenport", "528"), ("Ames", "500"), ("Sioux City", "511"), ("Waterloo", "507")],
    "KS": [("Wichita", "672"), ("Topeka", "666"), ("Overland Park", "662"), ("Salina", "674"), ("Lawrence", "660"), ("Manhattan", "665")],
    "KY": [("Louisville", "402"), ("Lexington", "405"), ("Bowling Green", "421"), ("Owensboro", "423"), ("Frankfort", "406")],
    "LA": [("Baton Rouge", "708"), ("New Orleans", "701"), ("Lafayette", "705"), ("Shreveport", "711"), ("Lake Charles", "706")],
    "MA": [("Boston", "021"), ("Worcester", "016"), ("Springfield", "011"), ("Lowell", "018"), ("Cambridge", "021")],
    "MD": [("Baltimore", "212"), ("Frederick", "217"), ("Annapolis", "214"), ("Rockville", "208"), ("Columbia", "210")],
    "MI": [("Grand Rapids", "495"), ("Detroit", "482"), ("Lansing", "489"), ("Ann Arbor", "481"), ("Kalamazoo", "490"), ("Flint", "485")],
    "MN": [("Minneapolis", "554"), ("Saint Paul", "551"), ("Rochester", "559"), ("Duluth", "558"), ("St. Cloud", "563"), ("Mankato", "560")],
    "MO": [("Kansas City", "641"), ("St. Louis", "631"), ("Springfield", "658"), ("Columbia", "652"), ("Jefferson City", "651")],
    "MT": [("Billings", "591"), ("Missoula", "598"), ("Bozeman", "597"), ("Great Falls", "594"), ("Helena", "596")],
    "NE": [("Omaha", "681"), ("Lincoln", "685"), ("Grand Island", "688"), ("Kearney", "688"), ("Norfolk", "687")],
    "NV": [("Reno", "895"), ("Las Vegas", "891"), ("Henderson", "890"), ("Carson City", "897"), ("Sparks", "894")],
    "NJ": [("Newark", "071"), ("Jersey City", "073"), ("Trenton", "086"), ("Princeton", "085"), ("Morristown", "079")],
    "NM": [("Albuquerque", "871"), ("Santa Fe", "875"), ("Las Cruces", "880"), ("Rio Rancho", "871")],
    "NY": [("Albany", "122"), ("Buffalo", "142"), ("Rochester", "146"), ("Syracuse", "132"), ("White Plains", "106"), ("Binghamton", "139")],
    "NC": [("Charlotte", "282"), ("Raleigh", "276"), ("Greensboro", "274"), ("Durham", "277"), ("Asheville", "288"), ("Wilmington", "284")],
    "OH": [("Columbus", "432"), ("Cleveland", "441"), ("Cincinnati", "452"), ("Dayton", "454"), ("Toledo", "436"), ("Akron", "443"), ("Westerville", "430"), ("Dublin", "430")],
    "OK": [("Oklahoma City", "731"), ("Tulsa", "741"), ("Norman", "730"), ("Stillwater", "740"), ("Lawton", "735"), ("Enid", "737")],
    "OR": [("Portland", "972"), ("Salem", "973"), ("Eugene", "974"), ("Bend", "977"), ("Medford", "975"), ("Hillsboro", "971")],
    "PA": [("Pittsburgh", "152"), ("Philadelphia", "191"), ("Harrisburg", "171"), ("Allentown", "181"), ("Lancaster", "176"), ("Erie", "165")],
    "SC": [("Charleston", "294"), ("Columbia", "292"), ("Greenville", "296"), ("Spartanburg", "293"), ("Myrtle Beach", "295")],
    "TN": [("Nashville", "372"), ("Memphis", "381"), ("Knoxville", "379"), ("Chattanooga", "374"), ("Franklin", "370"), ("Murfreesboro", "371")],
    "TX": [("Dallas", "752"), ("Houston", "770"), ("Austin", "787"), ("San Antonio", "782"), ("Fort Worth", "761"), ("Lubbock", "794"), ("Waco", "767"), ("Amarillo", "791")],
    "UT": [("Salt Lake City", "841"), ("Provo", "846"), ("Ogden", "844"), ("St. George", "847"), ("Lehi", "840")],
    "VA": [("Richmond", "232"), ("Norfolk", "235"), ("Roanoke", "240"), ("Arlington", "222"), ("Charlottesville", "229")],
    "WA": [("Seattle", "981"), ("Spokane", "992"), ("Tacoma", "984"), ("Bellevue", "980"), ("Yakima", "989"), ("Olympia", "985")],
    "WI": [("Milwaukee", "532"), ("Madison", "537"), ("Green Bay", "543"), ("Appleton", "549"), ("Eau Claire", "547"), ("La Crosse", "546")],
}

BIZ_A = """Summit Pioneer Keystone Heritage Cornerstone Lakeshore Ridgeline Northfield Clearwater Ironwood Redstone
Bluegrass Prairie Harborview Granite Silverline Evergreen Crestview Stonebridge Fairmont Windrose Oakhurst Meridian
Sterling Beacon Anchor Compass Frontier Highland Riverbend Maplewood Copperfield Brightwater Westbrook Eastgate
Midland Tri-County Allied Premier Liberty Patriot Capital Central Valley Coastal Mountain Gateway Crossroads""".split()
BIZ_B = """Holdings Partners Group Industries Enterprises Solutions Services Associates Supply Builders Mechanical
Electric Logistics Foods Dental Realty Motors Equipment Fabrication Packaging Plastics Landscaping Roofing
Plumbing Printing Pharmacy Fitness Veterinary Hardware Catering Staffing Consulting Design Engineering
Transport Farms Outfitters Bakery Brewing Insurance Advisors Homes Auto Machine Tool Freight Systems""".split()
BIZ_SUFFIX = ["LLC", "Inc.", "Co.", "LLC", "Inc.", "Corp.", "LLC", "& Sons", "Ltd."]

# Mail domains for fake customers. All sit under the reserved .example TLD so no address can reach a real mailbox.
CUSTOMER_MAIL_DOMAINS = ["inboxmail.example", "fastpost.example", "homelink.example", "skymail.example",
                         "netpost.example", "mailhaven.example", "webletter.example", "postbox.example"]

# Deliberately weak passwords. All satisfy AD complexity rules and appear in common cracking wordlists.
WEAK_PASSWORDS = ["Password1", "Welcome1", "P@ssw0rd", "Passw0rd!", "Qwerty123", "Football1", "Princess1",
                  "Sunshine1", "Iloveyou1", "Monkey123", "Charlie1", "Letmein1", "Michael1", "Jordan23",
                  "Abc12345", "Trustno1", "Dragon123", "Baseball1", "Welcome123", "Password123", "Changeme1",
                  "Shadow123", "Master123", "Superman1", "Jennifer1", "Mustang1", "Starwars1", "Whatever1"]
SEASONS = ["Spring", "Summer", "Autumn", "Winter", "Fall"]

WORDS = """amber anchor apple arrow aspen autumn badger bamboo banjo barley beacon birch bison blossom bramble breeze
brook canyon cedar cherry cider clover cobalt comet copper coral cotton coyote cricket crimson cypress daisy dawn
delta ember falcon fern fiddle finch forest fossil garnet ginger glacier granite harbor harvest hazel heron
hickory indigo iris ivory jasper juniper kettle lantern laurel lemon lilac linen lotus lunar maple marble meadow
mesa mint mosaic nectar nutmeg oak olive onyx orchid otter pebble pepper pewter pine plum prairie quartz quill
raven reef river robin saffron sage sierra silver sparrow spruce summit sunset thistle timber topaz tulip velvet
violet walnut willow winter wren zephyr""".split()

BIO_OPENERS = [
    "{first} joined {company} in {year} and has spent {years} years in {field}.",
    "{first} has been with {company} since {year}.",
    "Before joining {company} in {year}, {first} spent more than a decade in {field}.",
    "{first} came to {company} in {year} after leading teams in {field}.",
]
BIO_CLOSERS = [
    "Outside of work, {first} coaches youth soccer and serves on a local nonprofit board.",
    "{first} holds a degree from a state university and lives in {city} with family.",
    "{first} is a frequent speaker at regional industry events.",
    "When not at work, {first} is usually hiking, cooking or restoring an old motorcycle.",
    "{first} volunteers with a local food bank and mentors early-career professionals.",
    "{first} is an avid cyclist and a long-suffering fan of the local team.",
]

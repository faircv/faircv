"""Elenchi usati dall'Anonymizer per riconoscere luoghi, nomi e parole che rivelano il genere."""

# Capoluoghi, regioni e altri comuni grandi. I paesi piu' piccoli li segnala Gemini (livello 3).
PLACES = """
Agrigento|Alessandria|Ancona|Andria|Aosta|Arezzo|Ascoli Piceno|Asti|Avellino|Bari|Barletta|Belluno|Benevento|Bergamo|Biella|
Bologna|Bolzano|Brescia|Brindisi|Cagliari|Caltanissetta|Campobasso|Carbonia|Carrara|Caserta|Catania|Catanzaro|Cesena|Chieti|Como|
Cosenza|Cremona|Crotone|Cuneo|Enna|Fermo|Ferrara|Firenze|Foggia|Forlì|Frosinone|Genova|Gorizia|Grosseto|Iglesias|Imperia|
Isernia|L'Aquila|La Spezia|Latina|Lecce|Lecco|Livorno|Lodi|Lucca|Macerata|Mantova|Massa|Matera|Messina|Milano|Modena|Monza|
Napoli|Novara|Nuoro|Oristano|Padova|Palermo|Parma|Pavia|Perugia|Pesaro|Pescara|Piacenza|Pisa|Pistoia|Pordenone|Potenza|Prato|
Ragusa|Ravenna|Reggio Calabria|Reggio Emilia|Rieti|Rimini|Roma|Rovigo|Salerno|Sassari|Savona|Siena|Siracusa|Sondrio|Taranto|
Teramo|Terni|Torino|Trani|Trapani|Trento|Treviso|Trieste|Udine|Urbino|Varese|Venezia|Verbania|Vercelli|Verona|Vibo Valentia|
Vicenza|Viterbo|
Abruzzo|Basilicata|Calabria|Campania|Emilia[- ]Romagna|Friuli[- ]Venezia Giulia|Lazio|Liguria|Lombardia|Marche|Molise|Piemonte|
Puglia|Sardegna|Sicilia|Toscana|Trentino(?:[- ]Alto Adige)?|Umbria|Valle d'Aosta|Veneto|
Acerra|Afragola|Aversa|Battipaglia|Casoria|Castellammare di Stabia|Cava de' Tirreni|Ercolano|Giugliano in Campania|Giugliano|
Marano di Napoli|Marcianise|Nocera Inferiore|Nocera Superiore|Nola|Pagani|Pomigliano d'Arco|Portici|Pozzuoli|Scafati|
Somma Vesuviana|Sorrento|Torre Annunziata|Torre del Greco|
Acireale|Altamura|Anzio|Aprilia|Bagheria|Bitonto|Busto Arsizio|Carpi|Cerignola|Cinisello Balsamo|Civitavecchia|Empoli|Faenza|
Fiumicino|Foligno|Gallarate|Gela|Guidonia|Imola|Lamezia Terme|Legnano|Marsala|Mazara del Vallo|Modica|Molfetta|Moncalieri|
Montesilvano|Nettuno|Olbia|Pomezia|Rho|Rivoli|Rosarno|San Severo|Sesto San Giovanni|Tivoli|Velletri|Viareggio|Vigevano|Vittoria
""".replace("\n", "")

# Nomi di battesimo comuni in Italia: servono a distinguere "Giulia Bianchi" da "Data Analyst".
FIRST_NAMES = frozenset("""
adele adriana adriano agnese agostino alberto alda aldo alessandra alessandro alessia alessio alex alfonso alfredo alice amalia
amedeo amelia ana andrea angela angelica angelo anna annalisa annamaria antonella antonia antonio arianna armando arturo asia
aurora barbara beatrice benedetta benedetto bianca bruno camilla carla carlo carlotta carmela carmen carmine carolina caterina
cecilia cesare chiara ciro clara claudia claudio concetta corrado cosimo cristian cristiana cristiano cristina daniela daniele
danilo dario davide debora deborah denise diana diego domenico donatella edoardo elena eleonora elia elisa elisabetta emanuela
emanuele emilia emilio emma enrica enrico enzo erica erika ernesto ettore eugenio eva fabiana fabio fabiola fabrizio fatima
federica federico felice ferdinando filippo fiorella flavia flavio franca francesca francesco franco gabriele gabriella gaetano
gaia gennaro gerardo giacomo gianluca gianluigi gianmarco gianni ginevra gioia giorgia giorgio giovanna giovanni giulia giuliana
giuliano giulio giuseppe giuseppina grazia greta guido ida ignazio ilaria immacolata irene isabella ivan ivana jacopo jessica
katia lara laura leonardo letizia lidia liliana linda lisa livia lorena lorenza lorenzo luca lucia luciana luciano ludovica
luigi luisa manuel manuela mara marcella marcello marco margherita maria marianna mariarosaria marika mario marta martina marzia
massimiliano massimo matilde matteo mattia maurizio mauro melissa michela michele miriam mirko mohamed monica nadia nicola nicole
nicolo nicolò nicoletta noemi olga omar orlando ornella paola paolo pasquale patrizia patrizio piera pierluigi piero pietro
raffaele raffaella rebecca renato riccardo rita roberta roberto rocco romina rosa rosalia rosanna rosaria rosario rossana
rossella salvatore samuele sabrina santo santolo sara saverio serena sergio silvana silvia silvio simona simone sofia sonia stefania
stefano susanna tania teresa tiziana tiziano tommaso umberto valentina valeria valerio vanessa veronica vincenza vincenzo viola
virginia vito vittoria vittorio viviana walter yasmin
""".split())

# Radici di parole con desinenza -o/-a che rivelano il genere: "Laureata" e "Laureato" diventano "Laureato/a".
GENDERED_STEMS = (
    "nat|laureat|neolaureat|diplomat|neodiplomat|iscritt|abilitat|specializzat|appassionat|motivat|interessat|determinat|"
    "impiegat|addett|volontari|segretari|domiciliat|disoccupat|inoccupat|maestr|operai|architett|avvocat|psicolog|biolog|"
    "(?-i:Commess)"  # in minuscolo "commessa" e' quasi sempre un ordine di lavoro
)
# Desinenza -e/-a: "Infermiera" -> "Infermiere/a"
GENDERED_STEMS_E = "infermier|camerier|ragionier|ingegner|parrucchier|magazzinier|cassier"
# Femminili in -trice riportati alla forma generica in -tore ("matrice" o "calcolatrice" non sono in elenco).
FEMALE_TRICE = "ricerca|sviluppa|programma|collabora|coordina|amministra|educa|anima|opera|istrut|diret|media|reda|progetta|forma|vendi|tradut"

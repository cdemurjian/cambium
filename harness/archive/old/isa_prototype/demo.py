#!/bin/python
from pronto import Ontology
import pronto
import warnings
import progressbar
import spacy
warnings.filterwarnings("ignore", category=pronto.warnings.ProntoWarning)

nlp = spacy.load("en_core_sci_md")

@Language.factory("to_extractor")
def create_ppo_extractor(nlp, name):
    return PPOExtractorComponent(nlp)

nlp.add_pipe("to_extractor", after="ner")

test = """
The majority of trees (n = 2046) were sampled in the field for 15 ecophysiological traits. We took measurements during the seasons of 2009–2011 before bud set, unless otherwise indicated. Due to inherent physiological changes occurring after bud set (McKown et al., 2013), data collected in the ‘post-bud set’ phase were considered separately and are listed as such. We assessed 11 traits using gas exchange, and subsequent tissue sampling, on fully exposed, upper canopy leaves taking measurements once from each tree throughout May–August 2009–2010. All sampling was done on clear, sunny days between 08:00 h and 14:00 h using either a LI-COR 6400 or LI-COR 6400 XT portable infrared gas exchange system (LI-COR Biosciences, Lincoln, NE, USA). We measured three gas exchange traits directly including maximum photosynthetic rate (Amax; μmol CO2 m−2 s−1), stomatal conductance (gs; mol H2O m−2 s−1), and instantaneous water-use efficiency as determined by photosynthetic rate over transpiration under constant vapour pressure deficit (WUE; μmol CO2 mmol−1 H2O). Following gas exchange sampling, two leaf tissue discs (61 mm2) were taken using a standard, hand-held punch. Samples were oven dried at 50°C for 48 h and weighed to determine leaf mass per unit area (LMA; mg mm−2) and to calculate photosynthetic rate per unit dry mass (Amax/mass; μmol CO2 g−1 s−1). Between 2 and 2.5 mg of dried tissue was analysed for carbon (C) and nitrogen (N) content and stable isotope ratios (δ13C and δ15N, respectively; ‰) at the UC Davis Stable Isotope Facility (Davis, CA, USA). From these data, we calculated C to N ratio (C : N; mg/mg), leaf N content per unit dry mass (Nmass; mg/mg) and per unit area (Narea; mg mm−2), and photosynthetic N-use efficiency (NUE; μmol CO2 g−1 N s−1). δ13C values were used with correction for sampling date (McKown et al., 2013) to obtain net discrimination (Δleaf; ‰) as a proxy measure for time-integrated water-use efficiency. From harvested trees (see above), we also analysed 1 mg of dried, ground wood from a basal homogenized stem disk at the UBC Stable Isotope Facility to determine δ13Cwood. We measured trees for additional leaf traits, including number of emerging/preformed leaves per bud, leaf shape, seasonal LMA, and seasonal chlorophyll content. Between 8 and 20 buds from tree tips and high lateral branches were assessed for numbers of emerged leaves. Leaf shape was estimated by length : width ratio and binned into five shape categories (1, most orbicular; 5, most narrow). Leaf tissue samples for seasonal LMA were obtained using a hole punch and taken once from an upper canopy leaf on each tree during simultaneous sampling across the garden in spring and summer seasons. Chlorophyll absorbance measurements (Chl; unit-less) were taken on these same leaves for the chlorophyll content index (CCI) using a CCM-200 plus SPAD chlorophyll meter (Opti-Sciences Inc., Hudson, NH, USA).
""".lower()

doc = nlp(test)

# print ppos identified
for token in doc:
    if token._.is_to_term:
        print("http://purl.obolibrary.org/obo/{}\t\t{}".format(token._.to_id.replace(":","_"), token.text))
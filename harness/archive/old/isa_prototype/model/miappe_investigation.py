from isatools.model import Investigation

class MiappeInvestigation(Investigation):
    """An investigation maintains metadata about the project context and links
    to one or more studies. There can only be one Investigation in an ISA
    descriptor.

    Attributes:
        title: human-readable summarising the investigation
        description: human-readable describing the investigation
        submission date: date of submission to host repository
        public release date: date of first public release
        license: License for reuse of data. 
            Creative Commons licenses cover most use cases.
        miappe version: version of miappe used.
        associated publication: An identifier for a literature publication where the investigation is being describes. 
            Use of DOIS is recommended
    """

    def __init__(self, miappe_version="2.1", **kwargs):
        super().__init__(**kwargs)
        self.miappe_version=miappe_version
    
    def to_dict(self, ld=False):
        d = super().to_dict(ld=ld)
        d["miappeVersion"] = self.miappe_version
        return d

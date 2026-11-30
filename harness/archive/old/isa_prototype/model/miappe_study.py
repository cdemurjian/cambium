#!/bin/python

from isatools.model import Study

class MiappeStudy(Study):
    """Study is the central unit, containing information on the subjust under
    study, its characteristics and any treatments applied.
    """

    def __init__(self, 
        experiment_site_name="",
        observation_unit_hierarchy=None,
        growth_facility=None,
        culture_practices="",
        map_of_experimental_design=None,
        **kwargs
        ):
        super().__init__(**kwargs)

        if observation_unit_hierarchy is None:
            self.__observation_unit_hierarchy = []
        else:
            self.__observation_unit_hierarchy = observation_unit_hierarchy
        
        if growth_facility is None:
            self.__growth_facility = []
        else:
            self.__growth_facility = growth_facility
    
    @property
    def observation_unit_hierarchy(self):
        """:obj:`list`: levels of observation high to low
        """
        return self.__observation_unit_hierarchy
    
    @observation_unit_hierarchy.setter
    def observation_unit_hierarchy(self, val):
        if not isinstance(val, List):
            raise AttributeError("The object supplied is not a List")
        self.__observation_unit_hierarchy = val

    @property
    def growth_facility(self):
        """:obj:`OntologyAnnotation`: container for growth facility
        descriptors
        """
        return self.__growth_facility
    
    @growth_facility.setter
    def growth_facility(self, val):
        if val is not None and isinstance(val, OntologyAnnotation):
            self.__growth_facility = val
        else:
            raise AttributeError(
                "Growth facility must be of object type OntologyAnnotations."
            )

    def to_dict(self, ld=False):
        d = super().to_dict(ld=ld)
        d["growthFacility"] = self.growth_facility
        return d
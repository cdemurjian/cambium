#!/bin/python
import progressbar
from pronto import Ontology
from spacy.tokens import Doc, Span, Token
from spacy.matcher import PhraseMatcher
from spacy.util import filter_spans
from spacy.language import Language

class OntologyComponent(object):
    """
    Adds cv from trait ontologies to spacy PhraseMatcher for NER
    """
    name = "to_extractor"

    def __init__(self, nlp, label="TO"):
        """
        Initializes the pipeline and is run at .add_pipe()
        """
        self.label = label

        ppo = Ontology("http://purl.obolibrary.org/obo/to.owl")

        self.terms = {}
        patterns = []

        i = 0
        nr_terms = len(ppo.terms())
        bar = progressbar.ProgressBar(maxval=nr_terms, 
                                      widgets=[progressbar.Bar('=', '[', ']'), ' ', progressbar.Percentage()])
        
        bar.start()

        for term in ppo.terms():
            if term.name is not None:
                self.terms[term.name.lower()] = {'id': term.id}
                patterns.append(nlp(term.name))
            i += 1
            bar.update(i)

        bar.finish()

        self.matcher = PhraseMatcher(nlp.vocab, attr='LOWER')
        self.matcher.add(label, None, *patterns)

        # set extensions to tokens, spans and docs
        Token.set_extension("is_to_term", default=False, force=True)
        Token.set_extension("to_id", default=False, force=True)
        Token.set_extension("merged_concept", default=False, force=True)
        Doc.set_extension("has_tos", getter=self.has_tos, force=True)
        Doc.set_extension("tos", default=[], force=True)
        Span.set_extension("has_tos", getter=self.has_tos, force=True)

    def __call__(self, doc):
        """
        Incorporates to term to tokenizer dict for later iteration and retrieval
        """
        matches = self.matcher(doc)
        spans = [Span(doc, match[1], match[2], label=self.label) for match in matches]
        for i, span in enumerate(spans):
          span._.set("has_tos", True)
          for token in span:
               token._.set("is_to_term", True)
               token._.set("to_id", self.terms[span.text.lower()]["id"])

        with doc.retokenize() as retokenizer:
            for span in filter_spans(spans):
                retokenizer.merge(span, attrs={"_": {"merged_concept": True}})
                doc._.tos = list(doc._.tos) + [span]

        return doc
    # setter function for doc level
    def has_tos(self, tokens):
        return any([t._.get("is_to_term") for t in tokens])
        
import rlcompleter
c = rlcompleter.Completer({"alpha": 1, "alp": [1]}); print(c.complete("alp", 0), c.complete("alp", 1), c.complete("alp", 2)); print(c.complete("alp.app", 0))

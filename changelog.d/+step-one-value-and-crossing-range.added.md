Two lint rules refuse an LTspice deck LTspice stops on before the run, recorded on
LTspice 26: `step-one-value-ltspice`, a `.step` that results in one step (a list
of one value, or a sweep whose start and stop are the same), and
`meas-crossing-window-ltspice`, a `.meas` crossing (`WHEN`, `FIND ... WHEN`,
`TRIG ... TARG`) given `FROM` or `TO`; the finding names `TD=` instead.
`edit_schematic` refuses to write either, and `verify_circuit`'s `syntax` check
reports it (`linter_version` 16).

classdef SpiceCircuit < ltspice.SpiceEditor
    %SPICECIRCUIT Editable SPICE circuit compatibility facade.
    methods
        function obj = SpiceCircuit(path)
            obj@ltspice.SpiceEditor(path);
        end
    end
end

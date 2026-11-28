classdef LTSpiceLogReader < ltspice.LogReader
    %LTSPICELOGREADER PyLTSpice-compatible log-reader name.
    methods
        function obj = LTSpiceLogReader(path)
            obj@ltspice.LogReader(path);
        end
    end
end

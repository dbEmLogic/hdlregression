#
# Copyright (c) 2022 by HDLRegression Authors.  All rights reserved.
# Licensed under the MIT License; you may not use this file except in compliance with the License.
# You may obtain a copy of the License at https://opensource.org/licenses/MIT.
#
# Unless required by applicable law or agreed to in writing, software distributed under the License is distributed on
# an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and limitations under the License.
#
# HDLRegression AND ANY PART THEREOF ARE PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
# WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS
# OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
# OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH UVVM OR THE USE OR OTHER DEALINGS IN HDLRegression.
#


import os

from .sim_runner import SimRunner, OutputFileError
from ..report.logger import Logger
from ..hdlregression_pkg import os_adjust_path
from ..scan.hdl_regex_pkg import RE_VIVADO_WARNING, RE_VIVADO_ERROR


class VivadoRunner(SimRunner):
    """
    Runs tests with the Vivado simulator.

    Libraries are compiled with xvhdl/xvlog into <output>/library/xsim.dir/<library>.
    Each test is elaborated with xelab in its own test folder, so it gets its own
    snapshot, and the snapshot is then run with xsim.
    """

    SIMULATOR_NAME = "XSIM"
    ELABORATE_OPTION_FILE = "xelab_options.txt"

    def __init__(self, project):
        super().__init__(project)
        self.logger = Logger(name=__name__, project=project)
        self.project = project
        # (library name, configuration name) of the configurations that didn't compile
        self.failed_configurations = set()

    @classmethod
    def _is_simulator(cls, simulator) -> bool:
        return (simulator.upper() == cls.SIMULATOR_NAME)

    def _get_libraries_path(self) -> str:
        return os.path.abspath(os.path.join(self.project.settings.get_sim_path(),
                                            self.project.settings.get_output_path(),
                                            'library'))

    @staticmethod
    def _forward_slashes(path) -> str:
        return path.replace('\\', '/')

    def _get_compile_call(self, hdlfile) -> list:
        hdlfile_path = self._forward_slashes(hdlfile.get_filename_with_path())

        if hdlfile.check_file_type('vhdl'):
            sim_exec = self._get_simulator_executable('xvhdl')
        elif hdlfile.check_file_type('verilog') or hdlfile.check_file_type('systemverilog'):
            sim_exec = self._get_simulator_executable('xvlog')
        else:
            self.logger.error('Unknown HDLFile type')
            return []

        return_list = [sim_exec, "-work", hdlfile.get_library().get_name(), hdlfile_path]
        return_list += hdlfile._get_com_options(simulator=self.SIMULATOR_NAME)

        # Add code coverage arguments if needed
        if hdlfile.get_code_coverage() and self.project.hdlcodecoverage.get_code_coverage_settings():
            return_list += ['--coverage']

        return return_list

    def _compile_library(self, library, force_compile=False) -> 'HDLLibrary':
        compile_ok = True
        libraries_path = os_adjust_path(self._get_libraries_path())

        # Compile each HDL file
        for hdlfile in library.get_compile_order_list():
            if hdlfile.get_is_netlist():
                continue

            if hdlfile.get_need_compile() or force_compile:
                self.logger.debug('Recompiling file: %s' % (hdlfile.get_name()))
                success = self._run_cmd(command=self._get_compile_call(hdlfile), path=libraries_path)
                if not success:
                    compile_ok = False
                else:
                    hdlfile.update_compile_time()

        return library if compile_ok else None

    def _get_simulator_error_regex(self):
        return RE_VIVADO_ERROR

    def _get_simulator_warning_regex(self):
        return RE_VIVADO_WARNING

    def _get_netlist_call(self) -> str:
        return ''

    # ---------------------------------------------------------
    # Architecture selection
    # ---------------------------------------------------------

    @staticmethod
    def _has_several_architectures(test) -> bool:
        return test.get_is_vhdl() and len(test.get_tb().get_architecture()) > 1

    @staticmethod
    def _get_configuration_name(test) -> str:
        return "hdlregression_cfg_{}_{}".format(test.get_name(), test.get_arch().get_name())

    def _compile_configurations(self, test_list) -> None:
        """
        xelab can't select an architecture; it elaborates the last analysed one. A test of an
        entity with several architectures is therefore elaborated from a VHDL configuration
        that selects the architecture. Configurations must be in the library of their entity,
        so they are compiled here, before any test runs, and parallel tests never write to a
        library. A test whose configuration didn't compile fails in _simulate().
        """
        libraries_path = self._get_libraries_path()
        config_path = os.path.join(libraries_path, 'configurations')
        compiled = set()
        self.failed_configurations = set()

        for test in test_list:
            if not self._has_several_architectures(test):
                continue
            library_name = test.get_library().get_name()
            config_name = self._get_configuration_name(test)
            if (library_name, config_name) in compiled:
                continue
            compiled.add((library_name, config_name))

            config_file = os.path.join(config_path, "{}.{}.vhd".format(library_name, config_name))
            try:
                os.makedirs(config_path, exist_ok=True)
                with open(config_file, 'w') as file:
                    file.write("configuration {} of {} is\n".format(config_name, test.get_name()))
                    file.write("  for {}\n".format(test.get_arch().get_name()))
                    file.write("  end for;\n")
                    file.write("end configuration {};\n".format(config_name))
                success = True
            except OSError as error:
                self.logger.error("Failed to write {}: {}".format(config_file, error))
                success = False

            if success:
                command = [self._get_simulator_executable('xvhdl'), "-work", library_name,
                           self._forward_slashes(config_file)]
                command += self.project.settings.get_com_options(hdl_lang="vhdl")
                success = self._run_cmd(command=command, path=libraries_path)

            if not success:
                self.failed_configurations.add((library_name, config_name))
                self.logger.error("Failed to compile configuration {} for {}.{}".format(
                    config_name, library_name, test.get_name()))

    def simulate(self) -> bool:
        self._compile_configurations(self.get_test_list())
        return super().simulate()

    # ---------------------------------------------------------
    # Elaboration and simulation
    # ---------------------------------------------------------

    def _get_module_call(self, test, architecture_name):
        library_name = test.get_library().get_name()
        if self._has_several_architectures(test):
            return "{}.{}".format(library_name, self._get_configuration_name(test))
        return "{}.{}".format(library_name, test.get_name())

    def _get_descriptive_test_name(self, test, architecture_name, module_call):
        name = "{}.{}".format(test.get_library().get_name(), test.get_name())
        return "{}({})".format(name, architecture_name) if test.get_is_vhdl() else name

    @staticmethod
    def _get_snapshot_name(test) -> str:
        return test.get_name()

    @staticmethod
    def _quote(option) -> str:
        """Quotes an option for the xelab option file when it holds a space or '='."""
        option = str(option)
        if any(char in option for char in ' =\t'):
            return '"{}"'.format(option)
        return option

    def _get_elaborate_options(self, test, generic_call, module_call) -> list:
        """
        Options for xelab. They are written to an option file and read with 'xelab -f', which
        keeps '=' away from the xelab.bat wrapper on Windows: it splits arguments at '='.
        """
        libraries_path = self._get_libraries_path()
        options = []
        for library in self.project._get_library_container().get():
            if library.get_is_precompiled():
                continue
            library_path = os.path.join(libraries_path, 'xsim.dir', library.get_name())
            options += ['-L', "{}={}".format(library.get_name(), self._forward_slashes(library_path))]

        options += [module_call, '-s', self._get_snapshot_name(test)]

        # HDLRegression gives generics as '-gNAME=VALUE'; xelab takes '--generic_top NAME=VALUE'.
        if generic_call:
            for generic in (' ' + generic_call).split(' -g')[1:]:
                options += ['--generic_top', generic]

        options += self.project.settings.get_elaboration_options() or []
        return options

    def _write_run_do_file(self, test, generic_call, module_call):
        options = self._get_elaborate_options(test, generic_call, module_call)
        option_file = os.path.join(test.get_test_path(), self.ELABORATE_OPTION_FILE)
        try:
            with open(option_file, 'w') as file:
                file.write('\n'.join(self._quote(option) for option in options) + '\n')
        except Exception:
            raise OutputFileError(option_file)

    def _simulate(self, test, generic_call, module_call) -> bool:
        transcript_file = os.path.join(test.get_test_path(), "transcript")

        if self._has_several_architectures(test):
            configuration = (test.get_library().get_name(), self._get_configuration_name(test))
            if configuration in self.failed_configurations:
                # Without its configuration, xelab can't select the architecture of this test.
                test.clear_output()
                test.add_output("ERROR: configuration {}.{} didn't compile; the test wasn't run".format(
                    *configuration))
                test.inc_num_sim_errors()
                return False

        elaborate = [self._get_simulator_executable('xelab'), '-f', self.ELABORATE_OPTION_FILE]
        if not self._run_cmd(command=elaborate, path=test.get_test_path(), test=test):
            return False

        simulate = [self._get_simulator_executable('xsim'), self._get_snapshot_name(test), '-R']
        simulate += self.project.settings.get_sim_options() or []
        simulate += self.project.settings.get_runtime_options() or []
        return self._run_cmd(command=simulate, path=test.get_test_path(),
                             output_file=transcript_file, test=test)

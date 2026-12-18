#
# Copyright (c) 2022 by HDLRegression Authors.  All rights reserved.
# Licensed under the MIT License; you may not use this file except in compliance with the License.
# You may obtain a copy of the License at https://opensource.org/licenses/MIT.
#
# Unless required by applicable law or agreed to in writing, software distributed under the License is distributed on
# an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and limitations under the License.
#

"""
Tests that run the Vivado simulator (xsim). They are skipped when xsim is not on PATH.
"""

import os
import shutil
import sys

import pytest

import hdlregression.hdlregression as hdlregression_module
from hdlregression import HDLRegression
from hdlregression.run.hdltests import TestStatus
from hdlregression.run.vivado_runner import VivadoRunner
from hdlregression.settings import SimulatorDetector


if len(sys.argv) >= 2:
    """
    Remove pytest from argument list
    """
    sys.argv.pop(1)


pytestmark = pytest.mark.skipif(
    shutil.which("xsim") is None, reason="Vivado simulator (xsim) not on PATH"
)

TB_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "tb"))


def tb_file(name) -> str:
    return os.path.join(TB_DIR, name)


@pytest.fixture(autouse=True)
def run_in_tmp_path(tmp_path, monkeypatch):
    """Each test gets its own output folder."""
    monkeypatch.chdir(tmp_path)
    # HDLRegression places its output in the working directory it had when it was imported.
    monkeypatch.setattr(hdlregression_module, "sim_path", str(tmp_path))


def test_vivado_is_detected():
    assert SimulatorDetector().get_simulators_info()["VIVADO"] is True


def test_vivado_pass():
    hr = HDLRegression(simulator="VIVADO")
    hr.add_files(tb_file("tb_passing.vhd"), "passing_lib")
    hr.set_result_check_string("passing testcase")

    result = hr.start()

    (pass_list, fail_list, not_run_list) = hr.get_results()
    assert result == 0
    assert len(pass_list) == 1
    assert len(fail_list) == 0
    assert len(not_run_list) == 0
    assert "passing_lib.tb_passing.test" in "\t".join(pass_list)


def test_vivado_fail():
    hr = HDLRegression(simulator="VIVADO")
    hr.add_files(tb_file("tb_failing.vhd"), "failing_lib")
    hr.set_result_check_string("passing testcase")

    result = hr.start()

    (pass_list, fail_list, not_run_list) = hr.get_results()
    assert result == 1
    assert len(pass_list) == 0
    assert len(fail_list) == 1
    assert "failing_lib.tb_failing.test" in "\t".join(fail_list)


def test_vivado_testcases():
    hr = HDLRegression(simulator="VIVADO")
    hr.add_files(tb_file("tb_testcase.vhd"), "tc_lib")
    hr.set_result_check_string("testcase_arch: testcase [1-3]")

    result = hr.start()

    assert result == 0
    assert hr.get_num_pass_tests() == 3
    assert hr.get_num_fail_tests() == 0


def test_vivado_generics():
    hr = HDLRegression(simulator="VIVADO")
    hr.add_files(tb_file("tb_generics.vhd"), "gen_lib")
    hr.add_generics(
        entity="tb_generics", generics=["GC_GENERIC_1", 7, "GC_PATH", "a/b c"]
    )
    hr.set_result_check_string("TC[12] generic 1 = 7, generic 2 = 2, path = a/b c")

    result = hr.start()

    assert result == 0
    assert hr.get_num_pass_tests() == 2


def test_vivado_selects_each_architecture():
    hr = HDLRegression(simulator="VIVADO")
    for name in ("my_tb_ent.vhd", "my_tb_arch_1.vhd", "my_tb_arch_2.vhd", "my_tb_arch_3_4.vhd"):
        hr.add_files(tb_file(name), "arch_lib")
    hr.set_result_check_string("sim done")

    result = hr.start()

    assert result == 0
    tests = hr.runner.get_test_list()
    assert sorted(test.get_arch().get_name() for test in tests) == [
        "arch_1", "arch_2", "arch_3", "arch_4"
    ]
    for test in tests:
        arch = test.get_arch().get_name()
        output = "\n".join(test.get_output_no_format())
        assert "{} : sim done".format(arch) in output, output


def test_vivado_fails_test_when_its_configuration_does_not_compile(monkeypatch):
    """A test fails, and isn't elaborated, when the configuration for its architecture didn't compile."""
    run_cmd = VivadoRunner._run_cmd
    architectures_run = []

    def run_cmd_failing_for_arch_2(self, command, path="./", output_file=None, test=None):
        if any("hdlregression_cfg_my_tb_arch_arch_2" in str(argument) for argument in command):
            return False
        if test is not None:
            architectures_run.append(test.get_arch().get_name())
        return run_cmd(self, command, path=path, output_file=output_file, test=test)

    monkeypatch.setattr(VivadoRunner, "_run_cmd", run_cmd_failing_for_arch_2)

    hr = HDLRegression(simulator="VIVADO")
    for name in ("my_tb_ent.vhd", "my_tb_arch_1.vhd", "my_tb_arch_2.vhd", "my_tb_arch_3_4.vhd"):
        hr.add_files(tb_file(name), "arch_lib")
    hr.set_result_check_string("sim done")

    result = hr.start()

    assert result == 1
    status = {test.get_arch().get_name(): test.get_status() for test in hr.runner.get_test_list()}
    assert status == {
        "arch_1": TestStatus.PASS,
        "arch_2": TestStatus.FAIL,
        "arch_3": TestStatus.PASS,
        "arch_4": TestStatus.PASS,
    }
    assert "arch_2" not in architectures_run
    arch_2 = [test for test in hr.runner.get_test_list() if test.get_arch().get_name() == "arch_2"][0]
    assert "hdlregression_cfg_my_tb_arch_arch_2" in "\n".join(arch_2.get_output_no_format())


def test_vivado_verilog():
    hr = HDLRegression(simulator="VIVADO")
    hr.add_files(tb_file("tb_verilog.v"), "verilog_lib")
    hr.set_result_check_string("Passing test : testcase_[1-4]")

    result = hr.start()

    assert result == 0
    assert hr.get_num_pass_tests() == 4


def test_vivado_parallel_tests():
    hr = HDLRegression(simulator="VIVADO")
    hr.add_files(tb_file("tb_testcase.vhd"), "tc_lib")
    hr.set_result_check_string("testcase_arch: testcase [1-3]")
    hr.settings.set_num_threads(3)

    result = hr.start(threading=True)

    assert result == 0
    assert hr.get_num_pass_tests() == 3


def test_vivado_prints_no_debug_output(capsys):
    hr = HDLRegression(simulator="VIVADO")
    hr.add_files(tb_file("tb_passing.vhd"), "passing_lib")
    hr.set_result_check_string("passing testcase")

    hr.start()

    out = capsys.readouterr().out
    assert "starting sim" not in out
    assert "sim done" not in out

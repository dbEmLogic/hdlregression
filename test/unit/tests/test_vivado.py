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

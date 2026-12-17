"""Launch the standalone PyQt6 interface for the non-stationary example."""

from __future__ import annotations

import json
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PyQt6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from nonstationary_gui_workflow import (
    OUTPUT_FILES,
    VARIOGRAM_TYPES,
    SimulationConfig,
    SimulationResult,
    draw_results,
)


class NonstationaryWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("GaussianFFT - Non-stationary example")
        self.resize(1500, 950)
        self.process: QProcess | None = None
        self.result: SimulationResult | None = None
        self._temporary: tempfile.TemporaryDirectory | None = None
        self._cancelled = False
        self._closing = False
        self._stderr = ""

        self.variogram_type = QComboBox()
        self.variogram_type.addItems(VARIOGRAM_TYPES)
        self.dimensions = [self._integer(1, 100000, n) for n in (40, 40, 4)]
        self.sizes = [self._number(0.000001, 1e9, n) for n in (1000, 1000, 20)]
        self.dip = self._number(-90, 90, 0)
        self.main_range = self._number(0.000001, 1e9, 200)
        self.perp_range = self._number(0.000001, 1e9, 60)
        self.depth_range = self._number(0.000001, 1e9, 10)
        self.n_observations = self._integer(1, 1000000, 10)
        self.obs_uncertainty = self._number(0.0, 1000.0, 0.001)
        self.power = self._number(1.0, 1.99, 1.8)
        self.use_neigborhood = self._integer(0, 1, 1)
        self.use_azimuth_function = self._integer(0, 1, 1)
        self.use_obs_conditioning = self._integer(0, 1, 1)
        self.use_random_obs = self._integer(0, 1, 1)

        default_function_name = "non_constant"
        self.azimuth_function_name = QLineEdit(default_function_name)
        self.azimuth_function_name.setPlaceholderText(default_function_name)

        self.azimuth_value = self._number(0.0, 360.0, 60.0)
        default_map = Path(__file__).with_name("azimuth_map_2.irap")
        self.azimuth_map = QLineEdit(str(default_map) if default_map.is_file() else "")
        self.azimuth_map.setPlaceholderText(
            "Leave blank for the example's analytic azimuth"
        )
        self.output_directory = QLineEdit(str(Path.cwd() / "nonstationary_gui_output"))
        self.spacing_label = QLabel()
        self.spacing_label.setWordWrap(True)

        self.parameters = QGroupBox("Example inputs")
        form = QFormLayout(self.parameters)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.addRow("Variogram type", self.variogram_type)
        form.addRow("Power (between 1 and 2)", self.power)
        for label, inputs in (("cells", self.dimensions), ("size", self.sizes)):
            for axis, control in zip(("x", "y", "z"), inputs):
                form.addRow(
                    f"n{axis} ({label})" if label == "cells" else f"{axis}{label}",
                    control,
                )
        form.addRow("Dip (degrees)", self.dip)
        form.addRow("Main range", self.main_range)
        form.addRow("Perpendicular range", self.perp_range)
        form.addRow("Depth range", self.depth_range)
        form.addRow("Use obs in conditioning", self.use_obs_conditioning)
        form.addRow("Use random obs positions", self.use_random_obs)
        form.addRow("Observation points", self.n_observations)
        form.addRow("Observation uncertainty", self.obs_uncertainty)
        form.addRow(
            "Azimuth map (IRAP ASCII)", self._path_control(self.azimuth_map, False)
        )
        form.addRow("Use kriging neigborhood", self.use_neigborhood)
        form.addRow(
            "Use azimuth function (1) or constant (0)", self.use_azimuth_function
        )
        form.addRow("Constant azimuth value", self.azimuth_value)
        form.addRow("Output directory", self._path_control(self.output_directory, True))
        form.addRow(self.spacing_label)
        note = QLabel(
            "Shared noise; 36 azimuth bins; simple kriging; seed 872627.\n"
            "Map angles: RMS clockwise from north, using the example's +180 deg conversion.\n"
            "Map samples are stretched over the specified x/y field size."
        )
        note.setWordWrap(True)
        form.addRow(note)
        for widget in self.dimensions + self.sizes:
            widget.valueChanged.connect(self._update_spacing)
        self._update_spacing()

        self.run_button = QPushButton("Run example")
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setEnabled(False)
        self.run_button.clicked.connect(self.start_run)
        self.cancel_button.clicked.connect(self.cancel_run)
        actions = QHBoxLayout()
        actions.addWidget(self.run_button)
        actions.addWidget(self.cancel_button)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.status = QLabel("Ready. Choose inputs and an output directory.")
        self.status.setWordWrap(True)
        output_note = QLabel("Outputs:\n" + "\n".join(OUTPUT_FILES))
        output_note.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(self.parameters)
        left_layout.addLayout(actions)
        left_layout.addWidget(self.progress)
        left_layout.addWidget(self.status)
        left_layout.addWidget(output_note)
        left_layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidget(left)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(420)

        self.figure = Figure(figsize=(14, 9))
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.layer = self._integer(1, 1, 1)
        self.layer.setEnabled(False)
        self.layer.valueChanged.connect(self._redraw)
        self.show_obs = self._integer(0, 1, 0)
        self.show_obs.valueChanged.connect(self._redraw)
        plot_controls = QHBoxLayout()
        plot_controls.addWidget(NavigationToolbar2QT(self.canvas, self))
        plot_controls.addWidget(QLabel("Displayed layer"))
        plot_controls.addWidget(self.layer)

        plot_controls.addWidget(NavigationToolbar2QT(self.canvas, self))
        plot_controls.addWidget(QLabel("Show obs"))
        plot_controls.addWidget(self.show_obs)
        plots = QWidget()
        plot_layout = QVBoxLayout(plots)
        plot_layout.addLayout(plot_controls)
        plot_layout.addWidget(self.canvas)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(3000)
        self.tabs = QTabWidget()
        self.tabs.addTab(plots, "Results")
        self.tabs.addTab(self.log, "Run log")
        splitter = QSplitter()
        splitter.addWidget(scroll)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([460, 1040])
        self.setCentralWidget(splitter)

    @staticmethod
    def _integer(minimum: int, maximum: int, value: int) -> QSpinBox:
        control = QSpinBox()
        control.setRange(minimum, maximum)
        control.setValue(value)
        return control

    @staticmethod
    def _number(minimum: float, maximum: float, value: float) -> QDoubleSpinBox:
        control = QDoubleSpinBox()
        control.setDecimals(6)
        control.setRange(minimum, maximum)
        control.setValue(value)
        return control

    def _path_control(self, entry: QLineEdit, directory: bool) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        browse = QPushButton("Browse...")
        browse.clicked.connect(lambda: self._browse(entry, directory))
        layout.addWidget(entry)
        layout.addWidget(browse)
        return row

    def _browse(self, entry: QLineEdit, directory: bool) -> None:
        if directory:
            path = QFileDialog.getExistingDirectory(
                self, "Output directory", entry.text()
            )
        else:
            path, _ = QFileDialog.getOpenFileName(
                self,
                "Azimuth map",
                entry.text(),
                "IRAP ASCII (*.irap *.fgr);;All files (*)",
            )
        if path:
            entry.setText(path)

    def _update_spacing(self) -> None:
        spacing = [
            size.value() / count.value()
            for size, count in zip(self.sizes, self.dimensions)
        ]
        cells = int(np.prod([control.value() for control in self.dimensions]))
        self.spacing_label.setText(
            f"Spacing: dx={spacing[0]:.6g}, dy={spacing[1]:.6g}, dz={spacing[2]:.6g}\n"
            f"{cells:,} cells; three result fields: {cells * 24 / 2**20:.1f} MiB.\n"
            "Shared-noise tables: about 304 MiB, plus FFT padding and working arrays."
        )

    def configuration(self) -> SimulationConfig:
        config = SimulationConfig(
            variogram_type=self.variogram_type.currentText(),
            shape=tuple(control.value() for control in self.dimensions),
            field_size=tuple(control.value() for control in self.sizes),
            dip=self.dip.value(),
            power=self.power.value(),
            main_range=self.main_range.value(),
            perp_range=self.perp_range.value(),
            depth_range=self.depth_range.value(),
            use_obs_conditioning=self.use_obs_conditioning.value(),
            use_random_obs_locations=self.use_random_obs.value(),
            n_observations=self.n_observations.value(),
            obs_uncertainty=self.obs_uncertainty.value(),
            use_kriging_neigbourhood=self.use_neigborhood.value(),
            azimuth_map=str(
                Path(self.azimuth_map.text().strip()).expanduser().resolve()
            )
            if self.azimuth_map.text().strip()
            else "",
            use_azimuth_function=self.use_azimuth_function.value(),
            azimuth_function_name=self.azimuth_function_name.text().strip()
            if self.azimuth_function_name.text().strip()
            else "",
            azimuth_value=self.azimuth_value.value(),
            output_directory=str(
                Path(self.output_directory.text().strip()).expanduser().resolve()
            )
            if self.output_directory.text().strip()
            else "",
        )
        config.validate()
        return config

    def start_run(self) -> None:
        if self.process is not None:
            return
        try:
            config = self.configuration()
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid inputs", str(exc))
            return
        existing = [
            name
            for name in OUTPUT_FILES
            if (Path(config.output_directory) / name).exists()
        ]
        if (
            existing
            and QMessageBox.question(
                self,
                "Replace existing outputs?",
                "The following files will be replaced after computation:\n\n"
                + "\n".join(existing),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        if (
            np.prod(config.shape) > 1000000
            and QMessageBox.question(
                self,
                "Large simulation",
                "This grid exceeds one million cells. FFT padding and kriging may require "
                "many GiB of memory. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return

        try:
            self._temporary = tempfile.TemporaryDirectory(prefix="gaussianfft-gui-")
            directory = Path(self._temporary.name)
            config_path = directory / "config.json"
            config_path.write_text(json.dumps(asdict(config)))
        except OSError as exc:
            if self._temporary is not None:
                self._temporary.cleanup()
                self._temporary = None
            QMessageBox.critical(self, "Could not prepare worker", str(exc))
            return
        self._cancelled = False
        self._stderr = ""
        self.log.clear()
        self.log.appendPlainText(
            "Configuration:\n" + json.dumps(asdict(config), indent=2)
        )
        self.parameters.setEnabled(False)
        self.run_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.layer.setEnabled(False)
        self.progress.setRange(0, 0)
        self.status.setText("Running. Previous plots remain until this run succeeds.")
        self.tabs.setCurrentIndex(1)
        self.process = QProcess(self)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PYTHONUNBUFFERED", "1")
        self.process.setProcessEnvironment(environment)
        self.process.readyReadStandardOutput.connect(self._read_stdout)
        self.process.readyReadStandardError.connect(self._read_stderr)
        self.process.errorOccurred.connect(self._process_error)
        self.process.finished.connect(self._finished)
        arguments = [
            "-u",
            str(Path(__file__).with_name("nonstationary_gui_workflow.py")),
            "--config",
            str(config_path),
            "--result",
            str(directory / "result.npz"),
        ]
        if existing:
            arguments.append("--overwrite")
        self.process.start(sys.executable, arguments)

    def _read_stdout(self) -> None:
        if self.process is not None:
            text = bytes(self.process.readAllStandardOutput()).decode(
                "utf-8", errors="replace"
            )
            if text:
                self.log.appendPlainText(text.rstrip())

    def _read_stderr(self) -> None:
        if self.process is not None:
            text = bytes(self.process.readAllStandardError()).decode(
                "utf-8", errors="replace"
            )
            self._stderr = (self._stderr + text)[-16000:]
            if text:
                self.log.appendPlainText(text.rstrip())

    def _process_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            message = self.process.errorString()
            self.log.appendPlainText(message)
            self.status.setText("Failed to start worker.")
            QMessageBox.critical(self, "Worker failed to start", message)
            self._release_process()

    def cancel_run(self) -> None:
        if self.process is None or self._cancelled:
            return
        self._cancelled = True
        self.cancel_button.setEnabled(False)
        self.status.setText("Cancelling worker...")
        process = self.process
        process.terminate()
        QTimer.singleShot(3000, lambda: self._kill_if_running(process))

    def _kill_if_running(self, process: QProcess) -> None:
        if (
            self.process is process
            and process.state() != QProcess.ProcessState.NotRunning
        ):
            process.kill()

    def _finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self._read_stdout()
        self._read_stderr()
        if self._cancelled:
            self.status.setText("Cancelled. Any previous plots are unchanged.")
        elif exit_code != 0 or exit_status != QProcess.ExitStatus.NormalExit:
            message = self._stderr.strip() or f"Worker exited with code {exit_code}."
            self.status.setText("Run failed. See the run log.")
            QMessageBox.critical(self, "Simulation failed", message)
        else:
            try:
                result = SimulationResult.load(
                    Path(self._temporary.name) / "result.npz"
                )
                draw_results(self.figure, result, use_obs=self.use_obs_conditioning)
            except (OSError, ValueError, KeyError) as exc:
                self.status.setText("Could not load or plot worker results.")
                self.log.appendPlainText(str(exc))
                QMessageBox.critical(self, "Result error", str(exc))
            else:
                self.result = result
                self.layer.blockSignals(True)
                self.layer.setMaximum(result.unconditional.shape[2])
                self.layer.setValue(1)
                self.layer.blockSignals(False)
                self.canvas.draw_idle()
                self.status.setText(
                    "Finished. Outputs written; select a layer or use the plot toolbar."
                )
                self.progress.setRange(0, 1)
                self.progress.setValue(1)
                self.tabs.setCurrentIndex(0)
        self._release_process()
        if self._closing:
            self.close()

    def _release_process(self) -> None:
        if self.process is not None:
            self.process.deleteLater()
            self.process = None
        if self._temporary is not None:
            self._temporary.cleanup()
            self._temporary = None
        self.parameters.setEnabled(True)
        self.run_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.layer.setEnabled(self.result is not None)
        if self.progress.maximum() == 0:
            self.progress.setRange(0, 1)
            self.progress.setValue(0)

    def _redraw(self) -> None:
        if self.result is not None:
            draw_results(
                self.figure,
                self.result,
                self.layer.value() - 1,
                show_obs=self.show_obs.value(),
                use_obs=self.use_obs_conditioning.value(),
            )
            self.canvas.draw_idle()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.process is not None:
            answer = QMessageBox.question(
                self,
                "Stop simulation?",
                "Cancel the current run and close?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._closing = True
                self.cancel_run()
            event.ignore()
        else:
            event.accept()


def main() -> None:
    application = QApplication(sys.argv)
    window = NonstationaryWindow()
    window.show()
    sys.exit(application.exec())


if __name__ == "__main__":
    main()

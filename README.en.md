<p align="center"><img src="marca/marca_animada.svg" width="88" alt="Elocuente logo"></p>

<h1 align="center">Elocuente</h1>

<p align="center"><a href="README.md">Español</a> | <b>English</b></p>

Elocuente is an open suite for presurgical planning with fMRI and tractography on the Philips Ambition X 1.5 T and
Ingenia 3 T scanners. It builds the protocol, presents the paradigms in sync with the scanner, processes the studies
on a server inside the hospital network, where the data stays, and returns a web report and DICOM series.

It does the work of commercial planning software with AFNI, FSL and DIPY, and the report for each map records the
threshold, atlas and model used. The interface and the code are in Spanish.

<p align="center"><img src="docs/img/giro.webp" width="680" alt="Brain of a public volunteer rendered as dark glass, with the corticospinal tract, the arcuate fasciculus and the language map, rotating"></p>

> [!WARNING]
> It is not validated for clinical use yet. Every DICOM image it writes carries the caption
> "NO DIAGNÓSTICO - DEMOSTRACIÓN" (not for diagnosis, demonstration).

The images on this page come from two healthy OpenNeuro volunteers (ds000114 and ds000030, CC0 license), processed
with the suite itself.

## Contents

1. [What it does not do yet](#what-it-does-not-do-yet)
2. [How it is used](#how-it-is-used)
3. [System requirements](#system-requirements)
4. [Installation](#installation)
5. [What each stage does](#what-each-stage-does)
6. [Task fMRI](#task-fmri)
7. [Resting state](#resting-state)
8. [Language lateralization](#language-lateralization)
9. [Tractography](#tractography)
10. [Virtual scalpel](#virtual-scalpel)
11. [Quality control](#quality-control)
12. [Comparison with FSL](#comparison-with-fsl)
13. [Trigger box](#trigger-box)
14. [References](#references)

Environment variables, the API, the `caso.json` format and the output files are documented, in Spanish, in
[docs/REFERENCIA.md](docs/REFERENCIA.md).

## What it does not do yet

It still has to be validated at the hospital: scan subjects on the Ambition X and the Ingenia with the trigger box
and compare the maps with Philips IViewBOLD and, where possible, with direct cortical stimulation. Against FSL it has
already been compared on the public volunteers ([Comparison with FSL](#comparison-with-fsl)). Sending to PACS and
importing into surgical navigation have not been tested either.

Susceptibility distortion in the diffusion data is corrected only when the protocol includes a b0 with reversed
phase encoding, and the demo case has none. The corticobulbar pathway (face and mouth) is not reconstructed.
Resting-state maps use fixed MNI seeds, so a lesion that distorts the anatomy a lot can move them; `reposo.json`
records where each seed landed so it can be checked, and in the test volunteer the inferior frontal seeds ended up 7
and 8 mm from the language network that ICA found. The LI from a single task does not
replace the Wada test or direct cortical stimulation, and finding no fibers does not prove the bundle is absent.

## How it is used

<img src="docs/img/conexion_en.svg" width="100%" alt="The scanner sends a TTL pulse to the trigger box, which passes it to the console as a USB keystroke; the console shows the paradigm on the bore screen. The study DICOM and events.tsv reach the analysis server, which delivers the web report and the series to PACS">

Before the study we enter the lesion, handedness and scanner in the copilot, which then proposes paradigms
following the ASFNR algorithms, estimates the power of each one with a GLM simulated on noise measured on the
Ingenia 3 T, and prints the sheet for the technologist.

The resulting routine can be edited there (remove, add, reorder, repeat) and loaded into the console in one step.
A paradigm of your own joins it when it states which regions it tests. Task length comes from its blocks and the TR.
Times for the other sequences are estimates until you correct them or read them from a Philips ExamCard or the DICOM
headers of a study from your scanner, and the table states where each value came from.

<img src="docs/img/app_copiloto.png" width="100%" alt="Presurgical copilot with the case, the regions at risk, the session order and the estimated power of each paradigm">

In the control room, the console runs on an offline laptop and shows the paradigms on an extended monitor that faces
the bore; the frame is fitted to that screen. The trigger box turns every scanner pulse into a keystroke, and the
console writes the actual timing of every block to `events.tsv`.

<img src="docs/img/app_consola.png" width="100%" alt="Paradigm console with the clinical library, the block timeline and the run panel with triggers">

When the session ends, the "Analizar en el servidor" button opens the analysis page, where we upload the BOLD of
each run, the 3D T1, the diffusion and, if there is one, the lesion mask. The server can be any Linux machine on the
hospital network; it asks for a key on every call and must not be exposed to the internet. When it finishes it opens
the report and leaves the DICOM series ready to download as a zip or send to PACS.

<img src="docs/img/app_analisis.png" width="100%" alt="Analysis page with the console runs on the left and the pipeline stages progressing on the right">

The report has a NiiVue viewer in three planes and 3D with the maps, tracts and lesion, plus the virtual scalpel,
the lateralization curve, the motor table, resting state, quality control, and the methods with their limitations.
Series 9100 is a color Secondary Capture for any PACS. Series 9101 is a 12-bit monochrome MR with activation and
tracts burned in at maximum intensity, for Brainlab or StealthStation. Both share the T1 `FrameOfReferenceUID`.

<img src="docs/img/app_reporte.png" width="100%" alt="Web report of the ds000114 volunteer with the three-plane and 3D viewer, the lateralization curve, the motor table and the tracts">

## System requirements

We measured these with the full demonstration case (two tasks, T1 and diffusion from ds000114) in two setups. The
measurement machine is an ARM64 Linux server with 20 cores (10 Cortex-X925 at 3.9 GHz and 10 Cortex-A725 at 2.8 GHz),
128 GB of RAM, an NVMe disk and an NVIDIA GPU that only `eddy` uses; there we ran with `SUITE_HILOS=16`. For the
minimum we pinned the analysis to 4 of the slow cores with `taskset`, with `SUITE_HILOS=4` and the GPU turned off.

| | Minimum | Measured |
|---|---|---|
| System | 64-bit Linux (Ubuntu 22.04 or 24.04), ARM64 or x86-64 | Ubuntu, ARM64, Python 3.12 |
| Processor | 4 cores | with 4 cores the full case takes 2 h 26 min |
| Memory | 8 GB | 4.1 GB in the largest process, the same with 4 or 16 threads |
| Disk for the software | 13 GB | FSL 11 GB, AFNI 284 MB and the three Python environments 1.1 GB |
| Disk per study | 2 GB | 200 MB in the case folder and 1.6 GB in the cache |
| GPU | optional | with an NVIDIA GPU, the tracts stage drops from 1 h 36 min to 9 min |

Stage times for the same case:

| Stage | 20 cores and GPU | 4 cores, no GPU | Full cache |
|---|--:|--:|--:|
| Conversion and quality control | 1 s | 1 s | 2 s |
| fMRI, verb generation (173 volumes) | 14 min 38 s | 19 min 52 s | 0 s |
| fMRI, motor (184 volumes) | 14 min 20 s | 22 min 31 s | 1 s |
| Parenchyma | 1 min 17 s | 2 min 11 s | 10 s |
| Lateralization (MNI registration) | 2 min 49 s | 4 min 40 s | 8 s |
| Tracts, with `eddy` | 8 min 59 s | 1 h 35 min 52 s | 0 s |
| Scalpel, DICOM and report | 15 s | 24 s | 16 s |
| Total | 42 min 19 s | 2 h 25 min 31 s | 38 s |

On the minimum machine two thirds of the time goes to the tracts stage, almost all of it `eddy` on the CPU. Without a GPU it is worth sending the case
as soon as the scan ends: the two tasks are ready in about 45 minutes and the tracts arrive later. The demonstration
case comes in as NIfTI, so conversion does not include the `dcm2niix` step. A 152-volume resting-state run
(ds000030) took 17 min to preprocess with 16 threads. The console only needs Chrome or Edge and a video output for the
bore monitor.

## Installation

One computer can act as both server and console. On the server, first install [AFNI](https://afni.nimh.nih.gov/pub/dist/doc/htmldoc/background_install/main_toc.html) and
[FSL](https://fsl.fmrib.ox.ac.uk/fsl/docs/install/) with their official installers, then:

```bash
sudo apt install dcm2niix tcsh dcmtk
```

Then clone the repository and create three Python environments:

```bash
git clone <repository-url> elocuente && cd elocuente
python3 -m venv ~/venvs/dipy  && ~/venvs/dipy/bin/pip install dipy nibabel numpy scipy
python3 -m venv ~/venvs/hdlab && ~/venvs/hdlab/bin/pip install pydicom pillow nibabel numpy scipy
python3 -m venv ~/venvs/afni  && ~/venvs/afni/bin/pip install nilearn nibabel numpy scipy matplotlib
export SUITE_PYA=~/venvs/afni/bin/python SUITE_AFNI=~/abin SUITE_FSL=~/fsl
```

If AFNI or FSL live somewhere else, change those variables; the full list is in
[docs/REFERENCIA.md](docs/REFERENCIA.md#dependencias). Start the server with:

```bash
python3 pipeline/servidor_analisis.py
```

It listens on port 8790. On first run it creates `~/.config/suite_fmri/config.json`, mode 600, with the key you type
once in each browser. To test everything without a patient, download the ds000114 volunteer from OpenNeuro and run
the demonstration case, which also has a button on the analysis page:

```bash
aws s3 sync --no-sign-request s3://openneuro.org/ds000114 ~/datos/ds000114 \
  --exclude "*" --include "sub-07/ses-test/*" --include "*.json" --include "*.tsv" --include "dwi.bv*"
bash pipeline/suite_demo.sh
```

The console is at `http://<server>:8790/app/index.html`. To sync with the scanner you still need to build the
[trigger box](#trigger-box).

## What each stage does

<img src="docs/img/etapas_en.png" width="100%" alt="Eight slices of the same volunteer, one per stage: T1, tSNR, GLM, parenchyma clipping, language ROIs, tracts, virtual scalpel and a frame of DICOM series 9100">

<sub>Outputs of the demonstration case (ds000114, subject 07) in radiological convention. In panel 4, gray is what
the clipping removed. Panel 8 is an untouched frame of DICOM series 9100.</sub>

`pipeline/suite.py CASE` reads `CASE/caso.json` and writes `CASE/estado.json` whenever something changes; the
analysis page polls it every second. A stage that does not apply is skipped and says why: no language task means no
lateralization, and no diffusion means no tracts.

| # | Stage | Tool | What it does |
|:-:|---|---|---|
| 1 | Conversion | `dcm2niix -ba y` | Turns DICOM, zip or NIfTI into anonymized NIfTI with its JSON. Warns if the DICOM TR does not match the console's. |
| 2 | Quality control | `qc_bold.py` | Measures the raw BOLD. Blocks a resting-state run without physiological fluctuations. |
| 3 | fMRI per run | `tareas/fmri_tareas.py` | GLM of each task in the patient's T1 space. |
| 3′ | Resting state | `p7_reposo.py` | Its own preprocessing, and motor and language maps by seed connectivity. |
| 4 | Parenchyma | FSL `fast` | Gray and white matter mask on the T1 that AFNI already skull-stripped; every map is clipped to it. |
| 5 | Lateralization | FLIRT, FNIRT and `p2_lateralidad.py` | Language LI in Harvard-Oxford ROIs brought into the patient. |
| 5′ | Second pipeline | FSL FEAT and `p9_fsl.py` | Repeats each task analysis with another package and marks where it agrees with AFNI. The official map does not change. |
| 6 | Tracts | FSL `eddy`, DIPY and `p3_tractos.py` | Corrects eddy currents and motion; CST and arcuate on both sides with probabilistic CSD. |
| 7 | Virtual scalpel | `p6_bisturi.py` | Distance from the lesion to every activation, network and bundle. |
| 8 | DICOM | `p4_dicom.py` | Color series for PACS and 12-bit series for neuronavigation. |
| 9 | Report | `p5_reporte.py` | Viewer, scalpel, lateralization, resting state, tracts, quality and methods. |

The GLM, resting-state preprocessing, segmentation, MNI registration and tractography are the slowest steps, so they
are cached in `SUITE_CACHE` under a hash of the input. If the same series arrives again, the stage reuses the result
and says so.

## Task fMRI

<img src="docs/img/bold_senal.webp" width="100%" alt="EPI slice playing volume by volume with a crosshair on the peak voxel; on the right its signal is drawn over the block model">

<sub>Covert verb generation in the ds000114 volunteer (TR 2.5 s). The crosshair marks the voxel that best follows
the task. Its signal, averaged over 27 voxels with slow drift removed, is drawn over the blocks convolved with the
hemodynamic response; r = 0.90.</sub>

Each run goes through `afni_proc.py` with the blocks `tshift align volreg blur mask scale regress`. We correct slice
timing with the DICOM `SliceTiming` when it is present. The EPI is registered to the T1 with the `lpc+ZZ` cost,
`-giant_move` and `-check_flip`; the last one detects an EPI flipped left to right relative to the T1. Motion
correction uses the volume with the fewest outliers as reference and is concatenated with the registration, so there
is a single interpolation, to 2 mm. Then we smooth to 4 mm FWHM, mask with the intersection of EPI and T1, and scale
to percent signal change.

Each condition is modeled as a block (`BLOCK(duration,1)`, or `dmBLOCK` when durations vary) convolved with the
hemodynamic response, together with 6 motion parameters per run and slow drift. We estimate with REML and ARMA(1,1)
noise in `3dREMLfit` and censor volumes with more than 0.3 mm of motion or more than 5 % outlier voxels. When the run
has an active control, such as words against symbols, the contrast is task minus control. When it does not, each
condition is compared with rest; that gives the usual motor map, with the fingers, foot and lips somatotopy.

The threshold is the critical t for two-sided p < 0.001 given the model's degrees of freedom, with a minimum cluster
of 160 mm³. We then multiply the map by the FAST gray and white matter mask to remove pial veins and sulcal CSF, and
the report states how much was removed. For each map we report the peak, the suprathreshold volume, the LI and the
distance from the peak to its matching bundle: the arcuate of the dominant hemisphere for language, and the CST on
the peak's side for hand and foot. The face runs through the corticobulbar pathway, which is not reconstructed.

<img src="docs/img/bold_pasos_en.png" width="100%" alt="Four panels of the same slice: EPI aligned to T1, tSNR map, unthresholded verb t map and final thresholded map">

<p>
<img src="docs/img/superficie.jpg" width="49.5%" alt="Left cortex with the verbs, fingers, foot and lips maps">
<img src="docs/img/somatotopia.jpg" width="49.5%" alt="Top view with the foot medial and the hand and lips lateral on the precentral gyrus">
</p>

<sub>The volunteer's four maps on their own cortex, verbs in amber and fingers, foot and lips in cool tones, from
foot (medial) to lips (lateral) along the precentral gyrus. Color fades near the threshold instead of being cut off
(transparent thresholding, Allen 2012).</sub>

## Resting state

<img src="docs/img/reposo.jpg" width="100%" alt="Resting-state motor and language networks on a glass cortex, with the six seeds in amber">

<sub>Resting state from another public volunteer (ds000030, 152 volumes, TR 2 s). 129 usable volumes and 105
degrees of freedom remained, and hand-to-hand connectivity was r = 0.75. The motor network is turquoise, the
language network amber, and the dots are the six seeds.</sub>

A run marked as resting state first goes through quality control. If it passes, `p7_reposo.py preproc` preprocesses
it with AFNI in patient space (`despike tshift align volreg blur mask scale regress`). We regress out 12 motion
parameters with their derivatives, the eroded white matter signal and three principal components of eroded CSF,
censor at 0.2 mm or 5 % outliers, and apply a 0.01 Hz high-pass in the same step (`3dTproject`). We use no low-pass
because in a clinical run of 150 to 250 volumes the 0.01 to 0.1 Hz band-pass leaves too few degrees of freedom.

The seeds are 6 mm spheres defined in MNI and brought into the T1 with the inverse FNIRT warp. For motor we use the
hand knob on both sides. For language, the inferior frontal gyrus and posterior superior temporal gyrus on both sides
with equal weight, so the network does not start out tilted toward one hemisphere. Each network's series is the mean
of its seeds, and the map is the voxelwise Pearson r over the uncensored volumes, converted to
z = atanh(r)·√(df − 3). Because two slow series look alike by chance more often than two white ones, the degrees of
freedom are the smaller of what the regression leaves and Bartlett's effective number of samples,
N / (1 + 2 Σ ρ<sub>seed</sub>(k) ρ<sub>voxel</sub>(k)). The threshold matches the task (z > 3.29, p < 0.001).

The resting-state LI uses a threshold-weighted bootstrap that leaves out 10 mm around each seed, so the seed's local
autocorrelation does not inflate its side. If hand-to-hand connectivity does not exceed r = 0.4, the stage warns.
Resting-state maps enter as layers of their own in the viewer, the scalpel and the DICOM series, but they are not used
for peak-to-bundle distance, because the peak of a seed map is the seed itself. Without a language task,
lateralization reports the resting-state LI, but only as a guide and not in place of the task.

## Language lateralization

We register the skull-stripped T1 that AFNI leaves to MNI152 with FSL (12-DOF FLIRT and FNIRT) and keep the inverse. It is computed once per T1
and shared by lateralization and resting state. The ROIs come from Harvard-Oxford (maximum probability, 25 %
threshold), are split into left and right by MNI x, and are brought into the patient. The frontal ROI includes pars
opercularis and pars triangularis; the temporoparietal ROI, the posterior superior and middle temporal gyri, the
supramarginal and the angular gyrus.

LI is (L − R) / (L + R). We compute it with a threshold-weighted bootstrap (Wilke and Lidzba 2007) and, for
comparison, by voxel count at the report threshold. Above 0.2 is left, below −0.2 is right, and in between is
bilateral. The report plots LI against threshold to show whether dominance holds as the cutoff moves.

## Tractography

<img src="docs/img/tractos.jpg" width="100%" alt="Corticospinal tract and arcuate fasciculus on both sides, colored by direction">

<sub>CST and arcuate on both sides in the ds000114 volunteer, colored by direction.</sub>

First, FSL `eddy` corrects eddy currents and motion between volumes, replaces slices with signal dropout (`--repol`)
and rotates the bvecs. With an NVIDIA GPU it runs `eddy_cuda`, which took 7 minutes on the demo case; without one it
runs `eddy_cpu`. If the study includes a b0 with reversed phase encoding (`"b0_inverso"` in `caso.json`), `topup`
estimates the susceptibility field and `eddy` applies it. `median_otsu` gives the mask and we fit the tensor; FA is used for registration and as the stopping criterion. FA is
registered to FMRIB58 with FNIRT, and with the inverse the JHU tract atlas lands in diffusion space. The model is CSD
(Tournier 2007) with automatic response; with multi-shell data the shell is chosen with `--shell`. Tracking is
probabilistic, seeded inside each atlas tract where probability exceeds 25 %. Only fibers that stay in their
territory and reach both ends are kept: the CST from brainstem to cortex and the arcuate from frontal to temporal.
Finally, a rigid b0 to T1 registration by mutual information puts the fibers in T1 millimeters (`.tck`), with a
density map per bundle.

## Virtual scalpel

<img src="docs/img/bisturi.jpg" width="100%" alt="Red simulated lesion seen through a window in the cortex, with 5 and 10 mm margins, the hand map and the left CST">

<sub>A simulated 2.1 mL lesion in the ds000114 volunteer, seen through a window in the cortex, with 5 mm (red) and
10 mm (amber) margins. It is 2.4 mm from the fingers map (high risk) and 7.8 mm from the left CST (intermediate),
measured edge to edge.</sub>

The lesion is a NIfTI mask drawn on the T1 of the same study, with ITK-SNAP or 3D Slicer, uploaded in the "Lesión"
field and brought to the T1 grid by world coordinates. Against it we measure every task and resting-state map above
threshold within the parenchyma, and every reconstructed bundle; a bundle counts every voxel with at least one fiber,
which is the conservative choice. For each structure we compute the minimum edge-to-edge distance with a Euclidean
distance transform in millimeters that respects voxel size, plus the volume inside the lesion and the closest pair of
points. Under 5 mm the risk is high, 5 to 10 mm is intermediate and over 10 mm is low.

Surfaces reach the viewer downsampled to 2 mm, and the viewer crosshair acts as the scalpel tip: it measures the
distance to every structure with an error of about 1 mm. Clicking a table row jumps to the closest point, and the
resection margin, from 0 to 20 mm, shows what would be reached. In the DICOM series the lesion outline is red, in the
color series only.

## Quality control

Before processing, `qc_bold.py` measures on the raw NIfTI the tSNR, the lag-1 autocorrelation, the correlation
between neighboring voxels and the fraction of power between 0.01 and 0.1 Hz. A resting-state run with
autocorrelation or neighbor correlation under 0.10 is blocked, because a seed map from it would draw brain-shaped
noise. For a task this filter does not decide, since a block GLM produces a result even on white noise. There, what
counts is design power, which the copilot computes, and AFNI's quality control: motion, censoring and EPI-T1 Dice.

## Comparison with FSL

<img src="docs/img/validacion_en.png" width="100%" alt="Six axial slices showing agreement between Elocuente and FSL: verbs, fingers, foot and lips against FEAT, and the resting motor and language networks against MELODIC, with the seeds marked">

<sub>Amber where both agree, teal what only Elocuente found and white what only FSL found. Panels 1 to 4: ds000114
against FEAT, at p < 0.001 with a 160 mm³ minimum cluster. Panels 5 and 6: ds000030, the seed network at z > 3.29
against the MELODIC component at z > 3.</sub>

We ran FSL FEAT on the two tasks of the ds000114 volunteer with preprocessing as close as possible to the suite's:
the same initial volume dropped, slice timing correction, MCFLIRT, 4 mm smoothing, the 6 motion parameters as
regressors and BBR registration to the T1. The two packages still differ in the HRF, the temporal filter and the
noise model, so we did not expect identical maps. Both were thresholded at two-sided p < 0.001 and compared on the
same 2 mm grid.

| Map | Dice | Spatial r | Peak distance | Volume Elocuente / FEAT |
|---|--:|--:|--:|--:|
| Verbs | 0.67 | 0.78 | 4.5 mm | 224 / 194 mL |
| Fingers | 0.47 | 0.80 | 5.7 mm | 35 / 13 mL |
| Foot | 0.50 | 0.71 | 2.8 mm | 17 / 10 mL |
| Lips | 0.52 | 0.76 | 6.3 mm | 22 / 14 mL |

Peaks are 6.3 mm apart or less, about three voxels, and both programs find left-lateralized language (bootstrap LI
of 0.58 with Elocuente and 0.63 with FEAT). FEAT is more conservative on the motor tasks: its maps are a third to two
thirds the size of ours, and 67 to 86 % of what FEAT marks Elocuente marks too. The difference is at cluster edges,
which is what moves the distance to a lesion, so the report records the threshold used for every map.

For resting state we used MELODIC, which splits the signal into independent components without seeds. The ds000030
BOLD was preprocessed with FSL alone (MCFLIRT, BET, 4 mm and a 100 s high-pass), MELODIC chose 41 components, and for
each network we took the most similar one. The motor network agrees well: r = 0.72, Dice 0.71, and both hand seeds
fall inside the component. Language agrees less (r = 0.54, Dice 0.41); the closest component leans toward the
temporal lobes and leaves the frontal seeds out. That is why the resting-state LI is reported only as a guide.

Both comparisons can be rerun with `validacion/feat_vs_afni.py` and `validacion/melodic_vs_semillas.py`.

## Trigger box

<img src="docs/img/caja_pulso.webp" width="100%" alt="Animation of a pulse of light that enters through the coaxial cable and the BNC, crosses the H11L1 optocoupler, reaches the Raspberry Pi Pico, lights the front LED and leaves through the USB cable">

<sub>One TR, looping (2.5 s). The scanner's TTL pulse enters through the BNC, crosses the H11L1, the Pico reads it,
lights the LED and sends it over USB as a keystroke.</sub>

On the Philips, dyn/ang page, set "ext. trig. device" to Yes, "start at dyn." to 1 and "interval (dyn.)" to 1 (IFU
Ingenia Ambition R12.1, p. 950). The scanner's TTL pulse (4 V, 5 µs) goes through an H11L1 optocoupler into a
Raspberry Pi Pico, which passes it to the console as a USB keystroke or over a serial port. The optocoupler keeps the
scanner electrically isolated from the computer. The console marks every incoming pulse and its deviation in
milliseconds. The wiring diagram, parts list and firmware are in [`caja_trigger/`](caja_trigger/LEEME.md), with a
pulse generator for rehearsing without a scanner.

<img src="docs/img/caja.jpg" width="100%" alt="Model of the open trigger box in exploded view: isolated BNC, perfboard with the H11L1, resistors and protection diode, Raspberry Pi Pico, LED and test button">

## References

- Allen EA, Erhardt EB, Calhoun VD. Data visualization in the neurosciences: overcoming the curse of dimensionality. *Neuron* 2012.
- Biswal B, et al. Functional connectivity in the motor cortex of resting human brain using echo-planar MRI. *Magn Reson Med* 1995.
- Black DF, et al. ASFNR-recommended fMRI paradigm algorithms for presurgical language assessment. *AJNR* 2017.
- Cox RW. AFNI: software for analysis and visualization of functional magnetic resonance neuroimages. *Comput Biomed Res* 1996.
- Garyfallidis E, et al. DIPY, a library for the analysis of diffusion MRI data. *Front Neuroinform* 2014.
- Jenkinson M, et al. FSL. *NeuroImage* 2012.
- Jo HJ, et al. Mapping sources of correlation in resting state FMRI, with artifact detection and removal. *NeuroImage* 2010.
- Tournier JD, et al. Robust determination of the fibre orientation distribution in diffusion MRI. *NeuroImage* 2007.
- Wilke M, Lidzba K. LI-tool: a new toolbox to assess lateralization in functional MR-data. *J Neurosci Methods* 2007.
- NiiVue, web-based neuroimaging viewer: github.com/niivue/niivue

<p align="center"><img src="marca/marca_oscuro.svg" width="40" alt="Elocuente logo"><br><sub>Elocuente, by RadCortex. Open source under the MIT license. Not a certified medical device.</sub></p>

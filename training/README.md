# Teach the detector your own saplings

You film, mark the plants in your browser, leave training overnight, then measure the result on a place the model has never seen. No planted field is needed: nursery rows and a few potted seedlings work.

## 1. Set up the training computer (once)

Use Python 3.10 to 3.13. Plain `pip install torch` on Windows has no GPU support, and pip keeps that version if it is already there. So remove it, then install PyTorch from its GPU address. Run this inside the project folder:

```bash
pip uninstall -y torch torchvision
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu130
pip install -r requirements.txt
python -c "import torch; print(torch.cuda.is_available())"
```

The last line must print `True`. If it prints `False`, run all four commands again in order, then update the NVIDIA driver. For an older card (GTX 10 series or earlier), use `cu126` in place of `cu130`. The current list is on [pytorch.org](https://pytorch.org/get-started/locally/).

## 2. Find the plants

You don't need to buy many. The model needs to see many different plants, not own them.

- **Film at nurseries.** Ask first, then film their rows of the crops your demo will use, such as tomato, brinjal and chilli. Ask to film wilted or dried plants too, as nurseries often have some.
- **Buy one or two of each crop.** Use them for what a nursery won't let you do: tilt them, film them in new places, and rehearse. If you have two of a crop, leave one unwatered and film it each day as it dries.
- **Plant them in soil, or hide the pots,** if the demo plants won't be in pots.
- **Between clips,** change the tilt, order and background.

## 3. Film

Film 30 to 40 clips of 10 to 20 seconds, from the side, at the buggy's camera height, moving at the buggy's speed. Use the buggy's camera if you can.

| Vary this | Because |
| --- | --- |
| Morning, harsh noon and cloudy light | The demo's light is unknown |
| Upright, leaning a little, leaning a lot, both ways | Tilt is what you are measuring |
| Background: wall, people, grass, other plants | Otherwise it learns your wall, not the plant |
| **No saplings at all:** poles, chairs, swings, people, weeds | This is what stops false alarms |

Put the clips in one folder per place. The folder names matter:

```
data/field/clips/
    nursery/              used for training
    terrace/              used for training
    no_saplings/          no saplings anywhere in these clips
    test_nursery_2/       starts with "test": never trained on
    test_no_saplings/     a different place with no saplings
```

**Keep the test honest.** Film the test place somewhere else, such as a second nursery, with plants that appear in no other clip. If the model has already seen those plants, the score means nothing.

Then take the still pictures out of the clips, two for each second:

```bash
python training/frames.py
```

## 4. Label

```bash
python training/label.py
```

Your browser opens each picture with the current model's guesses. Fix them, then press **Enter**. Aim for 500 to 800 pictures, spread over all your clips rather than all from a few. Pictures in `no_saplings` folders are done for you.

| To | Do this |
| --- | --- |
| Add a plant | Drag a box around it, then click four stem points |
| Fix a plant | Drag its points or the corners of its box |
| Switch healthy and dry | **D** |
| Mark a stem point you can't see | **H** while placing points |
| Delete a wrong guess | Click it, then **Delete** |
| Skip a blurred picture | **→** |

**Label every picture the same way:**

- **Box:** tight around all the leaves and the stem down to the soil. Leave out the pot.
- **Point 1:** top of the main stem, where the newest leaves grow. Not a leaf tip.
- **Points 2 and 3:** on the stem, a third and two thirds of the way down.
- **Point 4:** where the stem meets the soil.
- **Dry:** drooping, curled, yellow or brown over about half the plant or more. One bad leaf is still healthy. If two of you label, agree on ten pictures together first.
- **Every sapling counts.** A plant left unmarked teaches the model to ignore plants. Mark plants cut off by the edge too, if you can see half or more.
- Weeds and background plants get no box.

Each picture is saved when you press Enter, so you can stop at any time. To share the work, give each person different place folders inside `data/field/images`, then combine the `labels` folders.

**The 30 December clips are already labelled.** This adds those labels to your pictures and keeps any you saved yourself. Then look through them with `label.py`:

```bash
python training/add_labels.py
```

**Make practice pictures with messy backgrounds.** A detector that only saw plain walls and floors misses plants in front of bags, benches or people. This cuts out your labelled plants and puts them in front of other pictures, some with the pot below the edge:

```bash
python training/mix_pictures.py --backgrounds path/to/any/pictures/without/saplings
```

## 5. Train overnight

Check the labels first. This takes seconds, and names any picture that needs fixing:

```bash
python training/train.py --check
```

Plug the laptop in, set Windows to never sleep while plugged in, and start:

```bash
python training/train.py
```

It stops by itself when it no longer improves, and saves `models/field.pt`. If the computer shuts down, carry on with `python training/train.py --resume`. If it runs out of GPU memory, add `--batch 8`.

Try a first round with about 200 pictures. Its model makes better guesses, so the rest go faster:

```bash
python training/label.py --model models/field.pt
```

## 6. Measure

```bash
python training/test_model.py
```

This compares the old and new models on your test places: saplings found, false alarms, healthy or dry, tilt and speed. It uses the live map's own limits.

For true tilt accuracy, take 20 photos, one plant in each, with the camera level and side-on. You can use the same few plants, tilted differently each time. Measure each lean with a protractor and end the file name with it, such as `plant07_25.jpg` for 25°. Put them in `data/field/protractor/` and run:

```bash
python training/test_model.py --protractor
```

Lean towards or away from the camera can't be seen from the side, so tilt these plants left or right.

**If a number is poor,** film and label more of exactly that, then train again: more clips without saplings for false alarms, more dry plants for missed dry ones. Never move test pictures into training.

## 7. Use it live

```bash
python backend/live_map.py --model models/field.pt
```

The map also names each plant as tomato, brinjal or chilli, using `models/crops.pt`. That model is separate and already trained on the 30 December clips and the 31 December workshop video, so your overnight training doesn't touch it. It only knows these three crops, and calls any other plant one of them.

For healthy or dry, add `--dry`. It uses `models/dry.pt` if that file exists, made from online pictures with `python training/train_dry.py data/online/houseplants`. That only reads your own pictures, to count false alarms, and it is untested on dry tomato, brinjal and chilli. The map then also marks dry plants in brown and lists them under **Needs attention**. With the old model it shows tilt only.

## Public photos

Public photos can add variety, but they don't replace your own clips. Two sets on Roboflow Universe are listed as CC BY 4.0, which means you must credit them:

- [Tomato seedling health](https://universe.roboflow.com/machinelearning-tbrpy/tomatoseedlinghealthdetection), 1,442 images, healthy and unhealthy
- [Missing seedling](https://universe.roboflow.com/research-rtlvm/missing-seedling), 540 images

Neither page says which angle the photos were taken from, and neither lists stem points. Look through them first, and use only side views. Copy those images into a folder such as `data/field/images/public_tomato/` and label them like your own. Don't put public photos in a test folder.

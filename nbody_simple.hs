{-# LANGUAGE OverloadedRecordDot #-}

-- Reference n-body simulation using direct O(n^2) summation.
-- Used as a golden comparison for the Barnes-Hut program. The acceleration
-- code here is written independently and shares nothing with it; only the
-- types, parsing, integration helpers, constants and output come from
-- Nbody_common.

import System.Environment (getArgs)

import Nbody_common

-- Acceleration at a target position caused by every other body in the list
-- a = g * m * (src - target) / (|src - target|^2 + eps^2)^(3/2)
-- Bodies at exactly the target position (the body itself) are skipped
-- Takes in the list of all bodies and the target position
-- Returns the summed acceleration Triple
directAcceleration :: [Body] -> Triple -> Triple
directAcceleration bodies targetPos = foldl' addSource tripleZero bodies
  where
    addSource :: Triple -> Body -> Triple
    addSource total source
      | source.pos == targetPos = total
      | otherwise = tripleAdd total (tripleScale factor offset)
      where
        offset = tripleSub source.pos targetPos
        softDistSqrd = tripleSquaredLength offset + eps * eps
        factor = g * source.mass / (softDistSqrd ** 1.5)

-- Sets every body's acceleration from all bodies in the list
-- Takes in a list of bodies
-- Returns the list of bodies with updated accelerations
directAccelerations :: [Body] -> [Body]
directAccelerations bodies = map updateBody bodies
  where
    updateBody body = body { acc = directAcceleration bodies body.pos }

-- One leapfrog step: half-kick, drift, new accelerations, half-kick
-- Takes in a list of bodies whose accelerations match their positions
-- Returns the list of bodies after one step
leapfrogStep :: [Body] -> [Body]
leapfrogStep bodies = map updateVelocity (directAccelerations drifted)
  where
    drifted = map (updatePosition . updateVelocity) bodies

-- Runs n leapfrog steps, forcing each step's list before the next
-- Takes in the number of steps and a list of bodies
-- Returns the list of bodies after n steps
loop :: Int -> [Body] -> [Body]
loop n bodies
  | n <= 0 = bodies
  | otherwise = foldr seq () next `seq` loop (n - 1) next
  where
    next = leapfrogStep bodies

-- Saves a snapshot every stepsPerSnapshot steps, snapshotCount in total
-- (the first snapshot is the input state)
-- Takes in steps per snapshot, number of snapshots and a list of bodies
-- Returns a list of snapshots
getSnapshots :: Int -> Int -> [Body] -> [[Body]]
getSnapshots stepsPerSnapshot snapshotCount bodies
  | snapshotCount <= 0 = []
  | otherwise =
      bodies : getSnapshots stepsPerSnapshot (snapshotCount - 1)
                 (loop stepsPerSnapshot bodies)

main :: IO ()
main = do
  args <- getArgs
  case args of
    [csvPath, stepsStr, snapshotsStr] -> do
      let stepsPerSnapshot = read stepsStr :: Int
          snapshotCount = read snapshotsStr :: Int
      contents <- readFile csvPath
      -- Initial accelerations, required for the first half-kick
      let bodies = directAccelerations (parseCSV contents)
      putStrLn $ "Bodies: " ++ show (length bodies)
      putStrLn $ "stepsPerSnapshot: " ++ show stepsPerSnapshot
      putStrLn $ "snapshotCount: " ++ show snapshotCount

      let snapshots = getSnapshots stepsPerSnapshot snapshotCount bodies
      writeFile "frames_simple.txt"
        (unlines (concat (zipWith bodiesToStrings [0 ..] snapshots)))

    _ -> putStrLn ("Usage: nbody_simple <bodies.csv> "
                   ++ "<stepsPerSnapshot> <snapshotCount>")

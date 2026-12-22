{-# LANGUAGE OverloadedRecordDot #-}

import System.Console.GetOpt
import System.Exit (exitSuccess)
import Text.Read (readMaybe)
import Control.Exception (evaluate)
import System.Environment (getArgs)

import qualified BarnesHut
import qualified Simple
import Common

defaultSettings :: Settings
defaultSettings = Settings
  { implementation = BarnesHut
  , inputPath = "bodies.txt" 
  , outputPath = "output_frames.txt"
  , theta = 0.5
  , eps = 1
  , dt = 0.01
  , parallelBuildDepth = 2
  , chunkSize = 256
  , steps = 5
  , snapshots = 100 
  } 

-- Note: Code related to input flag handling in the section below is
-- AI-Generated

-- Reads a flag's value, failing with a message that names the flag
readFlag :: Read a => String -> String -> a
readFlag name value = case readMaybe value of
  Just x  -> x
  Nothing -> error ("invalid value for --" ++ name ++ ": " ++ value)

-- Turns the --implementation value into an Implementation
parseImplementation :: String -> Implementation
parseImplementation "barnes-hut" = BarnesHut
parseImplementation "simple"     = Simple
parseImplementation other =
  error ("unknown implementation: " ++ other ++ " (expected barnes-hut or simple)")

-- Every command-line flag, and how it changes the Settings
-- Defaults in the help text are read from defaultSettings so they never drift
flags :: [OptDescr (Settings -> Settings)]
flags =
  [ Option [] ["implementation"]
      (ReqArg (\v s -> s { implementation = parseImplementation v }) "NAME")
      "barnes-hut or simple (default: barnes-hut)"
  , Option ['i'] ["input"]
      (ReqArg (\v s -> s { inputPath = v }) "FILE")
      ("input bodies file (default: " ++ defaultSettings.inputPath ++ ")")
  , Option ['o'] ["output"]
      (ReqArg (\v s -> s { outputPath = v }) "FILE")
      ("output frames file (default: " ++ defaultSettings.outputPath ++ ")")
  , Option [] ["theta"]
      (ReqArg (\v s -> s { theta = readFlag "theta" v }) "X")
      ("Barnes-Hut opening angle, 0 = exact (default: " ++ show defaultSettings.theta ++ ")")
  , Option [] ["eps"]
      (ReqArg (\v s -> s { eps = readFlag "eps" v }) "X")
      ("softening length (default: " ++ show defaultSettings.eps ++ ")")
  , Option [] ["dt"]
      (ReqArg (\v s -> s { dt = readFlag "dt" v }) "X")
      ("time step (default: " ++ show defaultSettings.dt ++ ")")
  , Option [] ["depth"]
      (ReqArg (\v s -> s { parallelBuildDepth = readFlag "depth" v }) "N")
      ("parallel tree build depth (default: " ++ show defaultSettings.parallelBuildDepth ++ ")")
  , Option [] ["chunk"]
      (ReqArg (\v s -> s { chunkSize = readFlag "chunk" v }) "N")
      ("bodies per traversal spark (default: " ++ show defaultSettings.chunkSize ++ ")")
  , Option [] ["steps"]
      (ReqArg (\v s -> s { steps = readFlag "steps" v }) "N")
      ("steps per snapshot (default: " ++ show defaultSettings.steps ++ ")")
  , Option [] ["snapshots"]
      (ReqArg (\v s -> s { snapshots = readFlag "snapshots" v }) "N")
      ("number of snapshots (default: " ++ show defaultSettings.snapshots ++ ")")
  ]

-- Turns the raw command-line words into Settings
-- Prints help and exits on -h/--help; fails with the usage text on bad input
parseSettings :: [String] -> IO Settings
parseSettings args
  | "-h" `elem` args || "--help" `elem` args = do
      putStr usage
      exitSuccess
  | otherwise = case getOpt Permute flags args of
      (updates, [], []) -> do
        -- Strict fields: forcing the record forces every read, so a bad
        -- number fails here and not halfway through the run
        settings <- evaluate (foldl (flip id) defaultSettings updates)
        case settingsProblems settings of
          []       -> return settings
          problems -> failWith problems
      (_, leftovers, errs) ->
        failWith (errs ++ map ("unexpected argument: " ++) leftovers)
  where
    usage = usageInfo "Usage: nbody [OPTIONS]" flags
    failWith messages = ioError (userError (unlines messages ++ usage))

-- Lists everything wrong with a Settings value (empty list = valid)
settingsProblems :: Settings -> [String]
settingsProblems s =
  [ "--theta must be >= 0"     | s.theta < 0 ] ++
  [ "--eps must be >= 0"       | s.eps < 0 ] ++
  [ "--dt must be > 0"         | s.dt <= 0 ] ++
  [ "--depth must be >= 0"     | s.parallelBuildDepth < 0 ] ++
  [ "--chunk must be > 0"      | s.chunkSize <= 0 ] ++
  [ "--steps must be > 0"      | s.steps <= 0 ] ++
  [ "--snapshots must be > 0"  | s.snapshots <= 0 ]

-- End of AI-Generated Section

-- Note that acceleration Triple is initialized to zero
parseBody :: String -> Body
parseBody line =
  case map read (words line) of
    [px, py, pz, vx, vy, vz, m]
      | m > 0 -> Body (Triple px py pz) (Triple vx vy vz) tripleZero m
      | otherwise -> error ("Invalid mass: " ++ line)
    _ -> error ("Invalid row: " ++ line)

-- Takes in the input of bodies and turns them into a List of Bodies
parseBodies :: String -> [Body]
parseBodies bodies = map parseBody (lines bodies)

-- Updates velocity of a single body by half a timestep
-- Takes in a dt and a body
-- Returns a body
updateVelocity :: Double -> Body -> Body
updateVelocity dt body = body { vel = body.vel `tripleAdd` ( (dt/2) `tripleScale` body.acc) }

-- Updates position of a single body by a timestep
-- Takes in a dt and a body
-- Returns a body
updatePosition :: Double -> Body -> Body
updatePosition dt body = body { pos = body.pos `tripleAdd` (dt `tripleScale` body.vel) }

-- Bodies to text
-- Used for saving as output
-- Takes in the snapshot id, list of bodies
-- returns a list of strings
bodiesToStrings :: Int -> [Body] -> [String]
bodiesToStrings snapshotIdx bodies = 
  [ unwords [show snapshotIdx, show px, show py, show pz, show body.mass]
  | body <- bodies
  , let Triple px py pz = body.pos ]

-- A full step through leapfrog integration
-- Takes in the dt, a function to update acceleration and a list of bodies
-- Returns the list of bodies after a step of the loop
leapfrogStep :: Double -> ([Body] -> [Body]) -> [Body] -> [Body]
leapfrogStep dt accelerateBodies bodies = secondVelocityBodies
  where
    firstVelocityBodies = map (updateVelocity dt) bodies
    positionBodies = map (updatePosition dt) firstVelocityBodies
    accelerationBodies = accelerateBodies positionBodies
    secondVelocityBodies = map (updateVelocity dt) accelerationBodies
 
-- Iterates through the loop n times
-- Takes in dt, an acceleration function, number of loop steps, and a list of bodies
-- Returns the list of bodies after n steps of the loop
loop :: Double -> ([Body] -> [Body]) -> Int -> [Body] -> [Body]
loop dt accelerateBodies n bodies
-- End of the loop, base case
  | n <= 0 = bodies
-- standard loop
  | otherwise = foldr seq () nextState `seq` loop dt accelerateBodies (n-1) nextState
  where
    nextState = leapfrogStep dt accelerateBodies bodies

-- Iterates through the loop and saves a snapshot every stepsPerSnapshot loops
-- for a total of snapshotCount snapshots
-- Takes in dt, an acceleration function, number of loop steps per snapshot,
-- total number of snapshots, and a list of bodies
-- Returns a list of lists of bodies, where each list is one snapshot
getLoopSnapshots :: Double -> ([Body] -> [Body]) -> Int -> Int -> [Body] -> [[Body]]
getLoopSnapshots dt accelerateBodies stepsPerSnapshot snapshotCount bodies
-- Base case
  | snapshotCount <= 0 = []
-- Recurse, and call loop stepsPerSnapshot amount of times
  | otherwise =
    bodies : getLoopSnapshots dt accelerateBodies stepsPerSnapshot (snapshotCount -1)
              (loop dt accelerateBodies stepsPerSnapshot bodies)

main :: IO ()
main = do
  args <- getArgs
  settings <- parseSettings args
  print settings

  contents <- readFile settings.inputPath
  let bodies = parseBodies contents

  -- Initial acceleration required for getLoopSnapshots
  let accelerateBodies = case settings.implementation of
        BarnesHut -> BarnesHut.accelerationsParallel settings
        Simple -> Simple.directAccelerations settings
      initBodies = accelerateBodies bodies

  -- Take the list of lists of bodies and turn them into actual output
  let snapshots = getLoopSnapshots settings.dt accelerateBodies settings.steps settings.snapshots initBodies
  writeFile settings.outputPath (unlines (concat (zipWith bodiesToStrings [0 ..] snapshots)))

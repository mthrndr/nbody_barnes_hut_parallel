{-# LANGUAGE BangPatterns #-}
{-# LANGUAGE OverloadedRecordDot #-}
{-# LANGUAGE DeriveFoldable #-}

import System.Environment (getArgs)
import Control.Parallel.Strategies (withStrategy, parListChunk, rseq, rpar, runEval)

import Nbody_common

data Octants a = Octants !a !a !a !a !a !a !a !a
  deriving (Show, Eq, Foldable)

data Octree
  = Empty
  | Leaf !Body
  | Branch
    { bMass :: !Double
    , bCom :: !Triple
    , octants :: !(Octants Octree)
    } deriving (Show, Eq)

-- Mass of a node
nodeMass :: Octree -> Double
nodeMass Empty = 0
nodeMass (Leaf body) = body.mass
nodeMass (Branch m _ _) = m

-- Center of mass of a node
nodeCom :: Octree -> Triple
nodeCom Empty = tripleZero
nodeCom (Leaf body) = body.pos
nodeCom (Branch _ com _) = com

-- Some constants
-- Minimum width to prevent infinite recursion on octree building
minWidth :: Double
minWidth = 1e-9
theta :: Double
theta =  0.5
-- Empty branch for use in Octree construction
emptyBranch :: Octree
emptyBranch =
  Branch 0 tripleZero (Octants Empty Empty Empty Empty Empty Empty Empty Empty)

-- Determine starting center and max width
maxSize :: [Body] -> (Triple, Double)
maxSize [] = error "maxSize: no bodies"
maxSize (body:rest) =
  let Triple x0 y0 z0 = pos body
      initBounds = (x0, x0, y0, y0, z0, z0)
      (minX, maxX, minY, maxY, minZ, maxZ) = foldl' step initBounds rest
      cx = (minX + maxX) / 2.0
      cy = (minY + maxY) / 2.0
      cz = (minZ + maxZ) / 2.0
      width = maximum [maxX - minX, maxY - minY, maxZ - minZ] + 1e-6
  in (Triple cx cy cz, width)
  where
    step (!mnX, !mxX, !mnY, !mxY, !mnZ, !mxZ) b =
      let Triple px py pz = pos b
      in (min mnX px, max mxX px, min mnY py, max mxY py, min mnZ pz, max mxZ pz)

-- Determines the center of an octant
-- Takes in the parent node's center Triple, width, and the octants idx
-- Returns the Octant's center Triple
subCenter :: Triple -> Double -> Int -> Triple
subCenter (Triple cx cy cz) w idx = Triple
  (if odd idx then cx + qw else cx - qw)
  (if odd (div idx 2) then cy + qw else cy - qw)
  (if odd (div idx 4) then cz + qw else cz - qw)
  where
    qw = w / 4

-- Determines which octant index a position triple goes into
-- Takes the center, the body's position, and returns an index
octantIndex :: Triple -> Triple -> Int
octantIndex (Triple cx cy cz) (Triple px py pz) =
  (if px >= cx then 1 else 0) +
  (if py >= cy then 2 else 0) +
  (if pz >= cz then 4 else 0)

-- Takes two positions and their masses, and outputs the weighted center
weightedCenter :: Triple -> Double -> Triple -> Double -> Triple
weightedCenter pos1 mass1 pos2 mass2 =
  tripleScale invTotalMass (scaledPos1 `tripleAdd` scaledPos2)
  where
    invTotalMass = 1/(mass1 + mass2)
    scaledPos1 = (tripleScale mass1 pos1)
    scaledPos2 = (tripleScale mass2 pos2)

-- Updates one position within a set of Octants
-- Takes in the Octant index, modification function, input and output
modifyOctant :: Int -> (a -> a) -> Octants a -> Octants a
modifyOctant idx f (Octants o0 o1 o2 o3 o4 o5 o6 o7) = case idx of
   0 -> Octants (f o0) o1 o2 o3 o4 o5 o6 o7
   1 -> Octants o0 (f o1) o2 o3 o4 o5 o6 o7
   2 -> Octants o0 o1 (f o2) o3 o4 o5 o6 o7
   3 -> Octants o0 o1 o2 (f o3) o4 o5 o6 o7
   4 -> Octants o0 o1 o2 o3 (f o4) o5 o6 o7
   5 -> Octants o0 o1 o2 o3 o4 (f o5) o6 o7
   6 -> Octants o0 o1 o2 o3 o4 o5 (f o6) o7
   7 -> Octants o0 o1 o2 o3 o4 o5 o6 (f o7)
   _ -> error "index out of bounds"


-- Uses modifyOctant to insert a single body into its relevant octant
addBody :: Triple -> Octants [Body] -> Body -> Octants [Body]
addBody center subOctants body =
  modifyOctant (octantIndex center body.pos) (body :) subOctants

-- Break a list of bodies into the respective 8 octants
-- Takes in the starting center and the list of bodies
-- Returns an Octant of that list of bodies in their respective Octant
subdivideBodiesToOctant :: Triple -> [Body] -> Octants [Body]
subdivideBodiesToOctant center bodies = foldl' (addBody center) emptyOctants bodies
  where
    emptyOctants = Octants [] [] [] [] [] [] [] []

-- Divides the octree if depth is greater than 0 and recursively calls itself
-- If depth is 0 call buildOctree on List of Bodies
buildOctreeParallel :: Int -> Triple -> Double -> [Body] -> Octree
buildOctreeParallel _ _ _ [] = Empty
buildOctreeParallel _ _ _ [body] = Leaf body
buildOctreeParallel depth center width bodies
  -- Reached base depth, call recursive
  | depth <= 0 = buildOctree center width bodies
  | otherwise  = Branch totalMass com children
  where
    Octants b0 b1 b2 b3 b4 b5 b6 b7 = subdivideBodiesToOctant center bodies

    buildChild idx octant =
      buildOctreeParallel (depth - 1) (subCenter center width idx)
                          (width / 2) octant

    -- Spark every child before the strict Octants forces them
    children = runEval $ do
      t0 <- rpar (buildChild 0 b0)
      t1 <- rpar (buildChild 1 b1)
      t2 <- rpar (buildChild 2 b2)
      t3 <- rpar (buildChild 3 b3)
      t4 <- rpar (buildChild 4 b4)
      t5 <- rpar (buildChild 5 b5)
      t6 <- rpar (buildChild 6 b6)
      t7 <- rpar (buildChild 7 b7)
      return (Octants t0 t1 t2 t3 t4 t5 t6 t7)

    totalMass = foldl' (\total child -> total + nodeMass child) 0 children
    weightedSum = foldl' addWeighted tripleZero children
    addWeighted total child =
      tripleAdd total (tripleScale (nodeMass child) (nodeCom child))
    com = tripleScale (1 / totalMass) weightedSum

-- Starts the octree
-- Takes in the starting center and width as well as the List of Bodies, and
-- Returns the completed Octree
buildOctree :: Triple -> Double -> [Body] -> Octree
buildOctree center width bodies =
  foldl' (flip (buildOctreeRecursive center width)) Empty bodies

-- Recursively builds the octree
-- Takes in the current node's center and width, the Body being inserted
-- and the current Octree
-- Returns the octree with the body inserted
buildOctreeRecursive :: Triple -> Double -> Body -> Octree -> Octree
-- Current node is empty, in which case create a new Leaf
buildOctreeRecursive _ _ body Empty = Leaf body
-- Current node is a Leaf, in which case it is either replaced by a branch or
-- merged if under minimum width
buildOctreeRecursive center width body (Leaf old)
  | width < minWidth  = Leaf (Body mergedPos tripleZero tripleZero mergedMass)
  | otherwise         = buildOctreeRecursive center width body splitLeaf
  where
    mergedPos = weightedCenter old.pos old.mass body.pos body.mass
    mergedMass = old.mass + body.mass
    splitLeaf = buildOctreeRecursive center width old emptyBranch
-- Current node is a branch, in which case we return an updated branch
buildOctreeRecursive center width body (Branch branchMass branchCom branchOctants) =
  Branch newMass newCom newOctants
  where
    idx = octantIndex center body.pos
    newMass = branchMass + body.mass
    newCom = weightedCenter branchCom branchMass body.pos body.mass
    childCenter = subCenter center width idx
    -- Partial application: pass in a function that needs an octree
    newOctants = modifyOctant idx (buildOctreeRecursive childCenter (width/2) body) branchOctants

-- Calculates the acceleration that a mass at one point causes at another
-- Takes in the source position, its mass, and the target position
-- Returns the acceleration triple
massAcceleration :: Triple -> Double -> Triple -> Triple
massAcceleration srcPos srcMass targetPos =
  tripleScale (g * srcMass * invR3) diff
  where
    diff = tripleSub srcPos targetPos
    r2 = tripleSquaredLength diff + eps * eps
    invR3 = 1 / (r2 * sqrt r2)

-- Traverses the octree to get acceleration on one body
-- Takes in the current node width, body position triple and current octree
-- Returns acceleration Triple
traverseOctree :: Double -> Triple -> Octree -> Triple
-- Empty node, no acceleration
traverseOctree _ _ Empty = tripleZero
-- Leaf node, calculate acceleration
traverseOctree _ bodyPos (Leaf leafBody)
  | leafBody.pos == bodyPos = tripleZero
  | otherwise = massAcceleration leafBody.pos leafBody.mass bodyPos
-- Branch node
traverseOctree width bodyPos (Branch branchMass branchCom branchOctants) -- Too far, treat as single node
  | widthSqrd < thetaSqrd * distSqrd = massAcceleration branchCom branchMass bodyPos
-- Recurse and fold accelerations together
  | otherwise = foldl' accAccel tripleZero branchOctants
  where
    thetaSqrd = theta * theta
    widthSqrd = width * width
    distSqrd = tripleSquaredLength (tripleSub branchCom bodyPos)
    accAccel accum octant = tripleAdd accum (octantAccel octant)
    octantAccel octant = traverseOctree (width/2) bodyPos octant

-- The parallelized function to call traverseOctree.
-- Takes in the size of the chunks, top node width, current octree and a list
-- of bodies to update
-- Returns updated List of Bodies
updateAcceleration :: Int -> Double -> Octree -> [Body] -> [Body]
updateAcceleration chunkSize width tree bodies =
  withStrategy (parListChunk chunkSize rseq) (map updateBody bodies)
  where
    updateBody body = body { acc = traverseOctree width body.pos tree }

-- A full step through leapfrog integration
-- Takes in chunk size, build parallel depth, and a list of bodies
-- Returns the list of bodies after a step of the loop
leapfrogStep :: Int -> Int -> [Body] -> [Body]
leapfrogStep chunkSize parallelBuildDepth bodies = secondVelocityBodies
  where
    firstVelocityBodies = map updateVelocity bodies
    positionBodies = map updatePosition firstVelocityBodies
    (center, width) = maxSize positionBodies
    octree = buildOctreeParallel parallelBuildDepth center width positionBodies
    accelerationBodies = updateAcceleration chunkSize width octree positionBodies
    secondVelocityBodies = map updateVelocity accelerationBodies
 
-- Iterates through the loop n times
-- Takes in chunk size, number of loop steps, and a list of bodies
-- Returns the list of bodies after n steps of the loop
loop :: Int -> Int -> Int -> [Body] -> [Body]
loop chunkSize parallelBuildDepth n bodies
-- End of the loop, base case
  | n <= 0 = bodies
-- standard loop
  | otherwise = foldr seq () nextState `seq` loop parallelBuildDepth chunkSize (n-1) nextState
  where
    nextState = leapfrogStep chunkSize parallelBuildDepth bodies

-- Iterates through the loop and saves a snapshot every stepsPerSnapshot loops
-- for a total of snapshotCount snapshots
-- Takes in the chunksize for acceleration, parallelBuildDepth, number of loop steps per snapshot,
-- total number of snapshots, and a list of bodies
-- Returns a list of lists of bodies, where each list is one snapshot
getLoopSnapshots :: Int -> Int -> Int -> Int -> [Body] -> [[Body]]
getLoopSnapshots chunkSize parallelBuildDepth stepsPerSnapshot snapshotCount bodies
-- Base case
  | snapshotCount <= 0 = []
-- Recurse, and call loop stepsPerSnapshot amount of times
  | otherwise = 
    bodies : getLoopSnapshots chunkSize parallelBuildDepth stepsPerSnapshot (snapshotCount -1)
              (loop chunkSize parallelBuildDepth stepsPerSnapshot bodies)

main :: IO ()
main = do
  args <- getArgs
  case args of
    [csvPath, depthStr, chunkStr, stepsStr, snapshotsStr] -> do
      let parallelBuilderDepth = read depthStr :: Int
          traversalChunkSize = read chunkStr :: Int
          stepsPerSnapshot = read stepsStr :: Int
          snapshotCount = read snapshotsStr :: Int
      contents <- readFile csvPath
      let bodies = parseCSV contents
          (center, width) = maxSize bodies
      putStrLn $ "Bodies: " ++ show (length bodies)
      putStrLn $ "parallelBuilderDepth: " ++ show parallelBuilderDepth
      putStrLn $ "traversalChunkSize: " ++ show traversalChunkSize
      putStrLn $ "stepsPerSnapshot: " ++ show stepsPerSnapshot
      putStrLn $ "snapshotCount: " ++ show snapshotCount
      putStrLn $ "Center: " ++ show center ++ ", width: " ++ show width

      -- Initial acceleration required for getLoopSnapshots
      let tree = buildOctree center width bodies
          updatedBodies = updateAcceleration traversalChunkSize width tree bodies

      -- Take the list of lists of bodies and turn them into actual output
      let snapshots = getLoopSnapshots traversalChunkSize parallelBuilderDepth stepsPerSnapshot snapshotCount updatedBodies
      writeFile "frames.txt" (unlines (concat (zipWith bodiesToStrings [0 ..] snapshots)))
   
    _ -> putStrLn ("Usage: nbody_barnes_hut <bodies.csv> "
                   ++ "<parallelBuilderDepth> <traversalChunkSize> <stepsPerSnapshot> <snapshotCount>")

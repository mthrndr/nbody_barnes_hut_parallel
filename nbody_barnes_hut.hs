{-# LANGUAGE BangPatterns #-}
{-# LANGUAGE OverloadedRecordDot #-}
{-# LANGUAGE DeriveFoldable #-}

import System.Environment (getArgs)
import Control.Parallel.Strategies (withStrategy, parListChunk, rseq)

data Triple = Triple
  { x :: !Double
  , y :: !Double
  , z :: !Double
  } deriving (Show, Eq)

-- Adds together two Triples
tripleAdd :: Triple -> Triple -> Triple
tripleAdd (Triple ax ay az) (Triple bx by bz) = Triple (ax+bx) (ay+by) (az+bz)

-- Subtracts one Triple from another
tripleSub :: Triple -> Triple -> Triple
tripleSub (Triple ax ay az) (Triple bx by bz) = Triple (ax-bx) (ay-by) (az-bz)

-- Scales a Triple by a double
tripleScale :: Double -> Triple -> Triple
tripleScale scalar (Triple px py pz) = Triple (px*scalar) (py*scalar) (pz*scalar)

-- Gives the squared length of a triple vector
tripleSquaredLength :: Triple -> Double
tripleSquaredLength (Triple px py pz) = px * px + py * py + pz * pz

data Body = Body
  { pos :: !Triple
  , vel :: !Triple
  , acc :: !Triple
  , mass :: !Double
  } deriving (Show, Eq)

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

-- Some constants
-- Minimum width to prevent infinite recursion on octree building
minWidth :: Double
minWidth = 1e-9
g :: Double
g = 1
theta :: Double
theta =  0.5
eps :: Double
eps = 1
dt :: Double
dt = 0.01
-- For use in empty triples
tripleZero :: Triple
tripleZero = Triple 0 0 0
-- Empty branch for use in Octree construction
emptyBranch :: Octree
emptyBranch =
  Branch 0 tripleZero (Octants Empty Empty Empty Empty Empty Empty Empty Empty)

-- Note that acceleration Triple is initialized to zero
parseBody :: String -> Body
parseBody line =
  case map read (words line) of
    [px, py, pz, vx, vy, vz, m]
      | m > 0 -> Body (Triple px py pz) (Triple vx vy vz) tripleZero m
      | otherwise -> error ("Invalid mass: " ++ line)
    _ -> error ("Invalid row: " ++ line)

-- Takes in the input of CSVs and turns them into a List of Bodies
parseCSV :: String -> [Body]
parseCSV csv = map parseBody (lines csv)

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
  tripleScale invTotalMass (tripleAdd scaledPos1 scaledPos2)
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

-- Break a list of bodies into the respective 8 octants
-- Takes in the starting center and the list of bodies
-- Returns an Octant of that list of bodies in their respective Octant
-- subdivideBodiesToOctant :: Triple -> [Body] -> Octants ([Body])

-- Divides the octree if depth is greater than 0 and recursively calls itself
-- If depth is 0 call buildOctree on List of Bodies
-- buildOctreeParallel :: Int -> Triple -> Double -> [Body] -> Octree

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
traverseOctree width bodyPos (Branch branchMass branchCom branchOctants)
-- Too far, treat as single node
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

main :: IO ()
main = do
  args <- getArgs
  case args of
    [csvPath, depthStr, chunkStr] -> do
      let parallelBuilderDepth = read depthStr :: Int
          traversalChunkSize = read chunkStr :: Int
      contents <- readFile csvPath
      let bodies = parseCSV contents
          (center, width) = maxSize bodies
      putStrLn $ "Bodies: " ++ show (length bodies)
      putStrLn $ "parallelBuilderDepth: " ++ show parallelBuilderDepth
      putStrLn $ "traversalChunkSize: " ++ show traversalChunkSize
      putStrLn $ "Center: " ++ show center ++ ", width: " ++ show width
      mapM_ print (take 5 (map acc bodies))
      let tree = buildOctree center width bodies
          updatedBodies = updateAcceleration traversalChunkSize width tree bodies
      mapM_ print (take 5 (map acc updatedBodies))
   
    _ -> putStrLn ("Usage: nbody_barnes_hut <bodies.csv> "
                   ++ "<parallelBuilderDepth> <traversalChunkSize>")
